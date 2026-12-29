#!/usr/bin/env python3
"""Derive smscript-vokoid.cc from ../src/smscript.cc: adds the script command

  vokoid <vowel node> <morph> <level> <dip dB> <overtone limit dB> <hiss>

It is applied to the output block. Only partials are morphed towards the vowel (a "seek" node that need not be
connected to the output); the noise of the consonant is kept. Then the level of the fundamental is moved by <level>
(0..1) towards "fundamental of the vowel - dip", and overtones above "overtones of the vowel relative to its
fundamental + limit" are reduced. The encoder stores part of the hiss of a fricative as partials, which harmonic
resynthesis turns into a tone; the fraction <hiss> (0..1) of what the morph removes from partials above 3 kHz is added to the noise bands.
"vokoid-noise <weight> <cap dB> <hiss dB>": noise below 3 kHz is limited to the noise of the vowel + cap (weighted), because the
noise bands contain bursts of residual 440 Hz voice at the edges of the consonant, which are exposed below a high
fundamental; noise above 3 kHz gets a gain of <hiss dB>. Default: 0 0 0, no change.
"vokoid-dark <dB>": overtones are lowered by this amount in addition (labial edges of [m]).
"vokoid-nasal <Hz> <dB> <bandwidth>": adds a nasal formant at a fixed frequency to the partials from 2 up. <dB> is its total
power relative to the fundamental: the resonance only distributes it, so notes whose partials miss the centre are not weaker.
VOKOID_SEED makes phases, detuning and noise reproducible.
With VOKOID_DUMP=1 the energy above 3 kHz in partials and in noise is printed for every block. "vokoid <node> 0 0 0 0 0" is a bypass.
"""
from pathlib import Path
here = Path (__file__).resolve().parent
s = (here.parent / "src/smscript.cc").read_text()
def rep (a, b):
  global s
  assert s.count (a) == 1, a
  s = s.replace (a, b)
rep ("""    out_block.assign (*output_node->result);
""", """    if (vok.node && (vok.morph > 0 || vok.level > 0))
      vokoid (*output_node->result, out_block);
    else
      out_block.assign (*output_node->result);
""")
rep ("""  void
  set_portamento_freq""", """  struct Vokoid { Node *node = nullptr; double morph = 0, level = 0, dip = 0, limit = 0, hiss = 0; } vok;
  double current_hz = 440, nasal_hz = 0, nasal_db = -100, nasal_width = 400, dark = 0, noise_weight = 0, noise_cap = 0, hiss_db = 0;
  void
  set_vokoid (const string& name, double morph, double level, double dip, double limit, double hiss)
  {
    vok = { find_node (name), morph, level, dip, limit, hiss };
    if (!vok.node->source)
      die ("vokoid needs a seek node: " + name);
  }
  static std::pair<double, double>
  harmonics_db (const RTAudioBlock& block) // fundamental, overtones
  {
    double h1 = 1e-12, ot = 1e-12;
    for (size_t i = 0; i < block.freqs.size(); i++)
      (sm_ifreq2freq (block.freqs[i]) < 1.5 ? h1 : ot) += block.mags_f (i) * block.mags_f (i);
    return { 10 * log10 (h1), 10 * log10 (ot) };
  }
  void
  vokoid (const RTAudioBlock& block, RTAudioBlock& out_block)
  {
    auto& source = *vok.node->source;
    source.correction.advance (time_ms - source.time_ms);
    source.time_ms = time_ms;
    RTAudioBlock vowel (&rt_memory_area), mixed (&rt_memory_area);
    source.correction.process_block (source.block, vowel);
    morph (mixed, true, block, true, vowel, vok.morph * 2 - 1, MorphUtils::MorphMode::DB_LINEAR);
    auto [vh1, vot] = harmonics_db (vowel);
    auto [h1, ot] = harmonics_db (mixed);
    const double gain = std::clamp (vok.level * (vh1 - vok.dip - h1), -30., 20.);
    const double excess = std::max (0., (ot - h1) - (vot - vh1) - vok.limit) * vok.level;
    auto resonance = [&] (double rel) {
      const double x = (rel * current_hz - nasal_hz) / (nasal_width / 2);
      return rel < 1.5 || rel * current_hz > 5000 ? 0 : 1 / (1 + x * x);
    };
    double nasal_sum = 1e-12;
    for (size_t i = 0; i < mixed.freqs.size(); i++)
      nasal_sum += resonance (sm_ifreq2freq (mixed.freqs[i]));
    const double nasal_power = nasal_db > -99 ? pow (10, (h1 + gain + nasal_db) / 10) / nasal_sum : 0;
    for (size_t i = 0; i < mixed.freqs.size(); i++)
      {
        const double db = gain - (sm_ifreq2freq (mixed.freqs[i]) < 1.5 ? 0 : excess + dark);
        mixed.mags[i] = std::clamp (mixed.mags[i] + sm_factor2delta_idb (pow (10, db / 20)), 0, 65535);
        const double extra = nasal_power * resonance (sm_ifreq2freq (mixed.freqs[i]));
        if (extra > 0)
          mixed.mags[i] = sm_factor2idb (sqrt (mixed.mags_f (i) * mixed.mags_f (i) + extra));
      }
    static const vector<double> factors = [] {
      NoiseBandPartition partition (32, 4096, 48000);
      vector<double> f;
      for (int i = 0; i < 32; i++)
        f.push_back (48000 * partition.bins_per_band (i) / 4096.);
      return f;
    }();
    double add[32] = { 0 }, partial_e = 0, noise_e = 0;
    auto collect = [&] (const RTAudioBlock& b, double sign) {
      for (size_t i = 0; i < b.freqs.size(); i++)
        {
          const double hz = sm_ifreq2freq (b.freqs[i]) * current_hz, e = 0.5 * b.mags_f (i) * b.mags_f (i);
          const int band = (1127 * log (1 + hz / 700) - 30) / 125; // see NoiseBandPartition
          if (sign > 0 && hz > 3000)
            partial_e += e;
          if (hz > 3000 && band >= 0 && band < 32)
            add[band] += sign * e;
        }
    };
    collect (block, 1);
    collect (mixed, -1);
    for (size_t i = 0; i < mixed.noise.size(); i++)
      {
        const double e = block.noise_f (i) * block.noise_f (i);
        if (i >= 14) // 2965 Hz
          noise_e += e * factors[i];
        if (i < 14)
          {
            const double over = 20 * log10 (std::max<double> (block.noise_f (i), 1e-10) / std::max<double> (vowel.noise_f (i), 1e-10)) - noise_cap;
            mixed.noise[i] = std::clamp (block.noise[i] + sm_factor2delta_idb (pow (10, -noise_weight * std::max (over, 0.) / 20)), 0, 65535);
            continue;
          }
        const double extra = add[i] > 0 && factors[i] > 0 ? vok.hiss * add[i] / factors[i] : 0;
        mixed.noise[i] = std::clamp (block.noise[i] + sm_factor2delta_idb (pow (10, hiss_db / 20)) + (extra > 0 ? sm_factor2delta_idb (sqrt ((e + extra) / std::max (e, 1e-20))) : 0), 0, 65535);
      }
    if (getenv ("VOKOID_DUMP"))
      fprintf (stderr, "HISS %f %g %g\\n", time_ms, partial_e, noise_e);
    out_block.freqs.assign (mixed.freqs);
    out_block.mags.assign (mixed.mags);
    out_block.noise.assign (mixed.noise);
  }
  void
  set_portamento_freq""")
rep ("""      else if (script_parser.command ("output", node_name))""",
"""      else if (script_parser.command ("vokoid", node_name, vp[0], vp[1], vp[2], vp[3], vp[4]))
        source.set_vokoid (node_name, vp[0], vp[1], vp[2], vp[3], vp[4]);
      else if (script_parser.command ("vokoid-nasal", vp[0], vp[1], vp[2]))
        {
          source.nasal_hz = vp[0];
          source.nasal_db = vp[1];
          source.nasal_width = vp[2];
        }
      else if (script_parser.command ("vokoid-dark", vp[0]))
        source.dark = vp[0];
      else if (script_parser.command ("vokoid-noise", vp[0], vp[1], vp[2]))
        {
          source.noise_weight = vp[0];
          source.noise_cap = vp[1];
          source.hiss_db = vp[2];
        }
      else if (script_parser.command ("output", node_name))""")
rep ('#include "svf.hh"', '#include "smnoisebandpartition.hh"\n#include "svf.hh"')
rep ("          source.require_output();\n", "          source.require_output();\n          source.current_hz = freq;\n")
rep ("      double d, f, v;\n", "      double d, f, v, vp[5];\n")
rep ("  Main main (&argc, &argv);\n", "  Main main (&argc, &argv);\n  if (getenv (\"VOKOID_SEED\"))\n    g_random_set_seed (atoi (getenv (\"VOKOID_SEED\")));\n")
(here / "smscript-vokoid.cc").write_text (s)
