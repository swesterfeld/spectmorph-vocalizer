// Licensed GNU LGPL v2.1 or later: http://www.gnu.org/licenses/lgpl-2.1.html

#include <cmath>
#include <cstdio>

#include <sys/resource.h>

#include "spectmorph.hh"
#include "retune.hh"
#include "retunealgos.hh"

using namespace SpectMorph;

using std::vector;

void
print_memory_usage (const std::string& where)
{
  printf ("=== memory usage (%s): ===\n", where.c_str());

  // Get Peak RSS from getrusage
  struct rusage usage;
  if (getrusage (RUSAGE_SELF, &usage) == 0)
    {
      printf (" - Peak RSS: %.2f MB\n", usage.ru_maxrss / 1024.0);
    }
  else
    {
      perror ("getrusage failed");
    }

  // Get Virtual Memory and Current RSS from /proc/self/statm
  FILE *fp = fopen ("/proc/self/statm", "r");
  if (!fp)
    {
      perror ("Failed to open /proc/self/statm");
      return;
    }

  long page_size = sysconf (_SC_PAGESIZE); // Get page size in bytes
  long vm_size, rss;
  if (fscanf (fp, "%ld %ld", &vm_size, &rss) != 2)
    {
      perror("Failed to read memory usage");
      fclose (fp);
      return;
    }
  fclose (fp);

  printf (" - Current RSS: %.2f MB\n", (rss * page_size) / (1024.0 * 1024.0));
  printf (" - Virtual Memory: %.2f MB\n", (vm_size * page_size) / (1024.0 * 1024.0));
}

static std::string
replace_extension (const std::string& filename, const std::string& ext)
{
  auto dot = filename.rfind ('.');
  auto slash = filename.rfind ('/');
  if (dot == std::string::npos || (slash != std::string::npos && dot < slash))
    return filename + ext;
  return filename.substr (0, dot) + ext;
}

static bool
write_retune (Audio& audio, const WavData& wav_data, const std::string& flac, const std::string& plan, double window_freq)
{
  std::string label_file = replace_extension (flac, ".txt");
  std::string retune_file = replace_extension (plan, ".retune");

  vector<Retune::Label> labels;
  if (!Retune::load_labels (label_file, labels))
    {
      fprintf (stderr, "mkplan: can't load labels: %s\n", label_file.c_str());
      return false;
    }
  if (wav_data.mix_freq() != audio.mix_freq)
    {
      fprintf (stderr, "mkplan: mix freq mismatch between flac and encoded audio\n");
      return false;
    }
  /* default: optimizer (mode "normal"); RETUNE_ALGORITHM selects another
   * algorithm from retunealgos.hh, for instance "modern" */
  const char *algo_name = getenv ("RETUNE_ALGORITHM");
  if (!algo_name)
    algo_name = "optimizer";
  const RetuneBench::Algorithm *algorithm = RetuneBench::find_algorithm (algo_name);
  if (!algorithm)
    {
      fprintf (stderr, "mkplan: unknown RETUNE_ALGORITHM '%s'\n", algo_name);
      return false;
    }
  RetuneBench::Params params;
  RetuneBench::PitchTrack track;
  vector<Retune::Frame> frames;
  if (!RetuneBench::front_end (audio, wav_data.samples(), labels, params.voicing, track) ||
      !RetuneBench::to_frames (track, *algorithm, params, frames))
    {
      fprintf (stderr, "mkplan: pitch analysis failed\n");
      return false;
    }
  const RetuneBench::PitchFrame *lowest = nullptr;
  for (const auto& frame : track.frames)
    if (frame.label != "_" && frame.label != "!" &&
        frame.f0 > 0 && frame.f0 < window_freq && (!lowest || frame.f0 < lowest->f0))
      lowest = &frame;
  if (lowest)
    fprintf (stderr, "mkplan: warning: %s: pitch drops to %.2f Hz at %.1f ms (%.2f semitones below the %.2f Hz bound)\n",
             flac.c_str(), lowest->f0, lowest->time_ms, 12 * std::log2 (window_freq / lowest->f0), window_freq);

  RetuneBench::store_envelopes (audio, wav_data.samples(), frames);
  if (!Retune::save (retune_file, frames, audio.fundamental_freq))
    {
      fprintf (stderr, "mkplan: can't write %s\n", retune_file.c_str());
      return false;
    }
  return true;
}

int
main (int argc, char **argv)
{
  Main main (&argc, &argv);
  if (argc != 7)
    {
      fprintf (stderr, "usage: mkplan <template> <flac> <plan> <volumes> <root-note> <lowest-interval>\n"
                       "  lowest-interval is a semitone offset from the root (0 for the root, -10 for ten below)\n");
      return 1;
    }
  int root_note;
  if (!sm_try_atoi (argv[5], root_note) || root_note < 0 || root_note > 127)
    {
      fprintf (stderr, "mkplan: root-note must be an integer MIDI note between 0 and 127\n");
      return 1;
    }
  int lowest_interval;
  if (!sm_try_atoi (argv[6], lowest_interval) || lowest_interval > 0 || lowest_interval < -root_note)
    {
      fprintf (stderr, "mkplan: lowest-interval must be an integer between %d and 0 semitones\n", -root_note);
      return 1;
    }
  Project project;
  project.set_mix_freq (48000);

  Error error = project.load (argv[1]);
  if (error)
    {
      fprintf (stderr, "%s: can't open input file: %s: %s\n", argv[0], argv[1], error.message());
      return 1;
    }

  WavData wav_data;
  if (!wav_data.load_mono (argv[2]))
    {
      fprintf (stderr, "%s: error loading %s\n", argv[0], argv[2]);
      return 1;
    }

  Instrument instrument;
  auto sample = instrument.add_sample (wav_data, argv[2]);
  sample->set_midi_note (root_note);

  auto tune = instrument.auto_tune();
  // Retuning is done by pYIN + labels below (Retune), stored as separate factors.
  tune.enabled = false;
  instrument.set_auto_tune (tune);

  auto enc_cfg = instrument.encoder_config();
  enc_cfg.enabled = true;

  const double window_note = root_note + lowest_interval;
  const double window_freq = 440 * std::exp2 ((window_note - 69) / 12);
  const double min_window_ms = std::max (10.0, 4000 / window_freq);
  enc_cfg.entries.push_back ({"min-frame-size", string_printf ("%f", min_window_ms)});

  instrument.set_encoder_config (enc_cfg);

  bool first = true;
  FILE *vol_file = fopen (argv[4], "w");
  if (!vol_file)
    {
      fprintf (stderr, "%s: can't open input file: %s\n", argv[0], argv[4]);
      return 1;
    }
  for (MorphOperator *op : project.morph_plan()->operators())
    {
      if (op->type_name() == "WavSource")
        {
          auto wav_source = dynamic_cast<MorphWavSource *> (op);
          wav_source->on_instrument_updated (wav_source->bank(), wav_source->instrument(), &instrument);
          while (project.rebuild_active (wav_source->object_id()))
             usleep (10 * 1000);
          project.try_update_synth();
          if (first)
            {
              int object_id = wav_source->object_id();
              auto wav_set = project.get_wav_set (object_id);
              for (vector<WavSetWave>::iterator wi = wav_set->waves.begin(); wi != wav_set->waves.end(); wi++)
                {
                  Audio *audio = wi->audio;
                  AudioTool::Block2Energy b2e (48000);

                  if (audio)
                    {
                      const double zero_values_at_start_ms = audio->zero_values_at_start / audio->mix_freq * 1000;

                      for (size_t i = 0; i < audio->contents.size(); i++)
                        {
                          const double energy = b2e.energy (audio->contents[i]);
                          const double target_energy = 0.05;
                          const double relative_volume = sqrt (energy / target_energy);

                          auto str = string_printf ("%f %f", audio->frame_step_ms * i - zero_values_at_start_ms + audio->frame_size_ms / 2, relative_volume); // avoid i18n
                          fprintf (vol_file, "%s\n", str.c_str());
                        }
                      if (!write_retune (*audio, wav_data, argv[2], argv[3], window_freq))
                        return 1;
                      audio->save (argv[3]);
                    }
                }
              first = false;
            }
        }
    }
  fclose (vol_file);

  //project.save (argv[3]);
  //print_memory_usage ("mkplan memory final");
}
