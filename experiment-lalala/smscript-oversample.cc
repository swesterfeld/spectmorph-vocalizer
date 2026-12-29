// Licensed GNU LGPL v2.1 or later: http://www.gnu.org/licenses/lgpl-2.1.html

#include "smlivedecoder.hh"
#include "smutils.hh"
#include "smmain.hh"
#include "smaudiotool.hh"
#include "smmicroconf.hh"
#include "smwavdata.hh"
#include "smformantcorrection.hh"
#include "smmorphutils.hh"
#include "svf.hh"
#include "paramsmoother.hh"

#include <optional>
#include <cstdlib>
#include <unordered_map>
#include <unordered_set>

using namespace SpectMorph;

using std::vector;
using std::string;

[[noreturn]] static void
die (const string& reason)
{
  fprintf (stderr, "%s\n", reason.c_str());
  exit (1);
}

// envelope points per harmonic in the .sm files (experiment, 1 = normal)
static int
env_oversample()
{
  static const int n = getenv ("ENV_OVERSAMPLE") ? atoi (getenv ("ENV_OVERSAMPLE")) : 1;
  return n;
}

class ScriptBlockSource : public LiveDecoderSource
{
  struct Source
  {
    AudioBlock block;
    FormantCorrection correction;
    double volume = 0;
    double time_ms = 0;
  };
  struct Node
  {
    size_t order;
    std::unique_ptr<Source> source;
    Node *left = nullptr, *right = nullptr;
    double weight = 0;
    // Recreated for every callback; its storage belongs to RTMemoryArea.
    std::optional<RTAudioBlock> result;
  };
  Audio my_audio;
  RTMemoryArea& rt_memory_area;
  std::unordered_map<string, std::unique_ptr<Node>> nodes;
  vector<Node *> render_order;
  Node *output_node = nullptr;
  bool triggered = false;
  double time_ms = 0;
  string label;
  FILE *frames_file {};
  const FormantCorrection::Mode formant_mode;

  Node *
  find_node (const string& name) const
  {
    auto it = nodes.find (name);
    if (it == nodes.end())
      die ("unknown node: " + name);
    return it->second.get();
  }
  void
  initialize_source (Source& source)
  {
    source.correction.set_mode (formant_mode);
    source.correction.set_max_partials (1000 * env_oversample());
    source.correction.set_fuzzy_resynth (20);
    source.correction.retrigger();
    source.time_ms = time_ms;
  }
public:
  ScriptBlockSource (float mix_freq, RTMemoryArea& rt_memory_area, FILE *frames_file,
                     FormantCorrection::Mode formant_mode = FormantCorrection::MODE_HARMONIC_RESYNTHESIS) :
    rt_memory_area (rt_memory_area),
    frames_file (frames_file),
    formant_mode (formant_mode)
  {
    my_audio.frame_size_ms = 40;
    my_audio.frame_step_ms = 10;
    my_audio.attack_start_ms = 10;
    my_audio.attack_end_ms = 20;
    my_audio.zeropad = 4;
    my_audio.loop_type = Audio::LOOP_NONE;
    my_audio.mix_freq = mix_freq;
  }
  void retrigger (int channel, float freq, int midi_velocity)
  {
    printf ("retrigger\n");
    triggered = true;
    for (auto& entry : nodes)
      if (entry.second->source)
        initialize_source (*entry.second->source);
    my_audio.fundamental_freq = freq;
  }
  void
  advance (double time_delta_ms)
  {
    time_ms += time_delta_ms;
  }
  Audio *audio()
  {
    return &my_audio;
  }
  bool
  rt_audio_block (size_t index, RTAudioBlock& out_block)
  {
    fprintf (frames_file, "%s\n", /* avoid i18n using string_printf */
        string_printf ("%f\t%f\t%s", time_ms / 1000, time_ms / 1000, label.c_str()).c_str());

    require_output();
    // Child nodes always precede their parents. Shared nodes occur once in
    // this plan, so stateful formant correction also runs once per callback.
    for (Node *node : render_order)
      {
        node->result.emplace (&rt_memory_area);
        auto& result = *node->result;
        if (node->source)
          {
            auto& source = *node->source;
            source.correction.advance (time_ms - source.time_ms);
            source.time_ms = time_ms;
            if (source.volume == 0)
              {
                result.noise.set_capacity (source.block.noise.size());
                for (size_t i = 0; i < source.block.noise.size(); i++)
                  result.noise.push_back (0);
              }
            else
              source.correction.process_block (source.block, result);
          }
        else if (node->weight == 0 || node->weight == 1)
          result.assign (*(node->weight == 0 ? node->left : node->right)->result);
        else
          morph (result, true, *node->left->result, true, *node->right->result,
                 node->weight * 2 - 1, MorphUtils::MorphMode::DB_LINEAR);
      }
    out_block.assign (*output_node->result);
    return true;
  }
  void
  set_audio_block (const string& name, const AudioBlock& in_block, double ratio, double volume_factor, double retune = 1)
  {
    if (!std::isfinite (volume_factor) || volume_factor < 0 || !std::isfinite (ratio) || ratio <= 0)
      die ("invalid source gain or pitch ratio: " + name);
    if (!std::isfinite (retune) || retune <= 0)
      die ("invalid retune factor: " + name);
    auto it = nodes.find (name);
    if (it == nodes.end())
      {
        auto node = std::make_unique<Node>();
        node->order = nodes.size();
        node->source = std::make_unique<Source>();
        if (triggered)
          initialize_source (*node->source);
        it = nodes.emplace (name, std::move (node)).first;
      }
    if (!it->second->source)
      die ("seek cannot replace morph node: " + name);
    auto& source = *it->second->source;
    source.volume = volume_factor;
    source.block = in_block;
    if (formant_mode == FormantCorrection::MODE_REPITCH)
      {
        // The decoder applies the target note. Apply the per-frame retune
        // factor here, since repitch mode passes the original partials through.
        if (retune != 1)
          for (auto& freq : source.block.freqs)
            freq = sm_freq2ifreq (std::clamp (sm_ifreq2freq (freq) * retune,
                                            double (sm_ifreq2freq (0)), double (sm_ifreq2freq (65535))));
      }
    else
      {
        // Harmonic resynthesis plays partial i at i * env_f0 with magnitude
        // env (i * ratio). Scaling both keeps the envelope in place.
        source.correction.set_ratio (ratio * retune * env_oversample());
        source.block.env_f0 *= retune;
      }
    // Zero gain is handled explicitly in rt_audio_block (no log of zero).
    if (volume_factor > 0)
      {
        const int delta = sm_factor2delta_idb (volume_factor);
        for (auto *values : { &source.block.mags, &source.block.noise, &source.block.env })
          for (auto& value : *values)
            value = std::clamp (value + delta, 0, 65535);
      }
  }
  void
  set_morph (const string& name, const string& left_name, const string& right_name, double weight)
  {
    if (!std::isfinite (weight) || weight < 0 || weight > 1)
      die ("morph weight must be between 0 and 1: " + name);
    Node *left = find_node (left_name), *right = find_node (right_name);
    auto it = nodes.find (name);
    if (it == nodes.end())
      {
        auto node = std::make_unique<Node>();
        node->order = nodes.size();
        node->left = left;
        node->right = right;
        it = nodes.emplace (name, std::move (node)).first;
      }
    // Immutable edges plus references to existing nodes guarantee a DAG.
    if (it->second->source || it->second->left != left || it->second->right != right)
      die ("cannot change node type or morph inputs: " + name);
    it->second->weight = weight;
  }
  void
  set_output (const string& name)
  {
    Node *root = find_node (name);
    if (root == output_node)
      return;
    output_node = root;
    render_order.clear();
    vector<Node *> pending { root };
    std::unordered_set<Node *> visited;
    while (!pending.empty())
      {
        Node *node = pending.back();
        pending.pop_back();
        if (!visited.insert (node).second)
          continue;
        render_order.push_back (node);
        if (!node->source)
          {
            pending.push_back (node->left);
            pending.push_back (node->right);
          }
      }
    std::sort (render_order.begin(), render_order.end(),
               [] (const Node *a, const Node *b) { return a->order < b->order; });
  }
  void
  require_output() const
  {
    if (!output_node)
      die ("process requires an output node");
  }
  void
  set_portamento_freq (float freq)
  {
    // ignore
  }
  void
  set_label (const string& s)
  {
    label = s;
  }
};

/* foo.sm -> foo.retune (written by mkplan): "time_ms factor ..." per frame */
static vector<double>
load_retune (const string& sm_file, size_t n_frames)
{
  string filename = sm_file;
  if (filename.size() > 3 && filename.substr (filename.size() - 3) == ".sm")
    filename.resize (filename.size() - 3);
  filename += ".retune";

  vector<double> factors;
  FILE *file = fopen (filename.c_str(), "r");
  if (!file)
    return factors;
  char buffer[1024];
  while (fgets (buffer, sizeof (buffer), file))
    {
      if (buffer[0] == '#')
        continue;
      char *end = nullptr;
      g_ascii_strtod (buffer, &end); // time_ms; locale independent parsing
      char *factor_start = end;
      double factor = g_ascii_strtod (factor_start, &end);
      if (end == factor_start || !std::isfinite (factor) || factor <= 0)
        die ("invalid line in " + filename);
      factors.push_back (factor);
    }
  fclose (file);
  if (factors.size() != n_frames)
    die (string_printf ("%s: %zd retune factors for %zd frames", filename.c_str(), factors.size(), n_frames));
  printf ("using retune factors from %s\n", filename.c_str());
  return factors;
}

int
main (int argc, char **argv)
{
  Main main (&argc, &argv);

  const bool no_formant_correction = argc == 5 && string (argv[4]) == "--no-formant-correction";
  if (argc != 4 && !no_formant_correction)
    {
      fprintf (stderr, "usage: smscript <script> <out_wav> <frames> [--no-formant-correction]\n");
      return 1;
    }

  MicroConf script_parser (argv[1]);
  if (!script_parser.open_ok())
    {
      fprintf (stderr, "error opening file %s\n", argv[1]);
      exit (1);
    }
  script_parser.set_number_format (MicroConf::NO_I18N);

  const int mix_freq = 48000;
  const int freq_slide_ms = 80;
  const double vibrato_attack = 0;
  const double vibrato_depth = 15;
  const double vibrato_frequency = 4;
  // Slow glides can otherwise turn into repeated pitch reversals at 4 Hz.
  ParamSmoother<SmootherType::linear> vibrato_depth_smoother { vibrato_depth };
  vibrato_depth_smoother.reset (mix_freq, 0.030);

  FILE *frames_file = fopen (argv[3], "w");
  if (!frames_file)
    {
      fprintf (stderr, "error opening file %s\n", argv[3]);
      exit (1);
    }

  SVF high_shelf;
  double hsh_freq = 312;
  ParamSmoother<SmootherType::linear> hsh_gain_smoother { 0 };
  high_shelf.reset (mix_freq);
  hsh_gain_smoother.reset (mix_freq, 0.001);

  RTMemoryArea rt_memory_area;
  ScriptBlockSource source (mix_freq, rt_memory_area, frames_file,
                            no_formant_correction ? FormantCorrection::MODE_REPITCH
                                                  : FormantCorrection::MODE_HARMONIC_RESYNTHESIS);
  LiveDecoder live_decoder (&source, mix_freq);

  double freq = 440; // will be overwritten from script
  double target_freq = 0;
  double freq_factor = 0;
  int    freq_steps = 0;

  live_decoder.set_vibrato (true, vibrato_depth, vibrato_frequency, vibrato_attack);
  live_decoder.retrigger (0, freq, 127);

  vector<std::unique_ptr<Audio>> audio_vector;
  vector<vector<double>> retune_vector; // per audio: optional per frame retune factors

  vector<float> output;
  while (script_parser.next())
    {
      int i;
      string s, node_name, left_name, right_name;
      double d, f, v;

      if (script_parser.command ("load", s))
        {
          printf ("loading %s as audio %zd\n", s.c_str(), audio_vector.size());

          std::unique_ptr<Audio> audio = std::make_unique<Audio>();
          Error error = audio->load (s);
          assert (!error);

          retune_vector.push_back (load_retune (s, audio->contents.size()));
          audio_vector.push_back (std::move (audio));
        }
      else if (script_parser.command ("process", i))
        {
          source.require_output();
          if (i <= 0)
            die ("process sample count must be positive");
          size_t offset = output.size();
          output.resize (output.size() + i);
          vector<float> freq_in (i);
          double block_vibrato_depth = vibrato_depth;
          for (auto &f : freq_in)
            {
              block_vibrato_depth = vibrato_depth_smoother.get_next();
              if (freq_steps)
                {
                  freq *= freq_factor;
                  freq_steps--;
                }
              f = freq;
            }
          live_decoder.set_vibrato (true, block_vibrato_depth, vibrato_frequency, vibrato_attack);
          live_decoder.process (rt_memory_area, i, freq_in.data(), output.data() + offset);
          for (size_t s = offset; s < offset + i; s++)
            {
              float dummy = 0;
              high_shelf.set_params (SVF::HSH, hsh_freq, /* Q_inv */ 1 / 0.34, hsh_gain_smoother.get_next());
              high_shelf.process_s<SVF::HSH> (&output[s], &dummy);
            }

          double time_ms = i / 48000. * 1000;
          source.advance (time_ms);
        }
      else if (script_parser.command ("freq-glissando", f))
        {
          vibrato_depth_smoother.set_target (0);
          if (target_freq == 0)
            freq = f;
          target_freq = f;
          freq_steps = mix_freq / 1000;
          freq_factor = pow (target_freq / freq, 1.0 / freq_steps);
        }
      else if (script_parser.command ("freq", f))
        {
          vibrato_depth_smoother.set_target (vibrato_depth);
          if (target_freq != f)
            {
              if (target_freq == 0) /* start of the audio file */
                {
                  target_freq = f;
                  freq = f;
                }
              else
                {
                  target_freq = f;
                  freq_steps = mix_freq / 1000. * freq_slide_ms;
                  freq_factor = pow (target_freq / freq, 1.0 / freq_steps);
                }
            }
        }
      else if (script_parser.command ("seek", node_name, i, d, v))
        {
          if (i < 0 || size_t (i) >= audio_vector.size() || !std::isfinite (d))
            die ("invalid seek model or position");
          const auto& active_audio = audio_vector[i];

          if (active_audio->contents.empty())
            die ("cannot seek an empty model");
          int start = 0;
          int end = active_audio->contents.size() - 1;
          int index = std::clamp (sm_round_positive (std::clamp (d, 0.0, 1.0) * end), start, end);

          const auto& retune = retune_vector[i];
          source.set_audio_block (node_name, active_audio->contents[index], freq / active_audio->fundamental_freq, v,
                                  retune.empty() ? 1 : retune[index]);
        }
      else if (script_parser.command ("label", s))
        {
          source.set_label (s);
        }
      else if (script_parser.command ("morph", node_name, left_name, right_name, d))
        {
          source.set_morph (node_name, left_name, right_name, d);
        }
      else if (script_parser.command ("output", node_name))
        {
          source.set_output (node_name);
        }
      else if (script_parser.command ("high-shelf-gain", d))
        {
          hsh_gain_smoother.set_target (d);
        }
      else
        {
          script_parser.die_if_unknown();
        }

    }
  WavData wav_data (output, 1, 48000, 24);
  if (!wav_data.save (argv[2]))
    {
      fprintf (stderr,"export to file %s failed: %s\n", argv[2], wav_data.error_blurb());
      return 1;
    }
  fclose (frames_file);
  return 0;
}
