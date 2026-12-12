// Licensed GNU LGPL v2.1 or later: http://www.gnu.org/licenses/lgpl-2.1.html

/* Batch tool for comparing retuning algorithms (see RETUNE-REQUIREMENTS.md).
 *
 *   retune-dump pitch <cache dir> <item.sm>...
 *       run the pYIN front end (slow) and write <cache dir>/<item>.pitch;
 *       needs <item>.flac and <item>.txt next to each .sm
 *
 *   retune-dump retune <algorithm> <cache dir> <out dir>
 *       run an algorithm on all cached items (fast) and write
 *       <out dir>/<item>.retune
 *
 *   retune-dump list
 *       list the registered algorithms (retunealgos.hh)
 */

#include "spectmorph.hh"
#include "retunealgos.hh"

#include <filesystem>
#include <algorithm>

using namespace SpectMorph;
using std::string;
using std::vector;

static string
replace_extension (const string& s, const string& ext)
{
  return s.substr (0, s.rfind ('.')) + ext;
}

static string
basename_of (const string& s)
{
  return std::filesystem::path (s).filename().string();
}

static int
cmd_pitch (int argc, char **argv)
{
  const string cache_dir = argv[2];
  int errors = 0;
  for (int a = 3; a < argc; a++)
    {
      const string sm = argv[a];
      Audio audio;
      if (audio.load (sm))
        {
          fprintf (stderr, "retune-dump: can't load %s\n", sm.c_str());
          errors++;
          continue;
        }
      WavData wav;
      if (!wav.load_mono (replace_extension (sm, ".flac")))
        {
          fprintf (stderr, "retune-dump: can't load flac for %s\n", sm.c_str());
          errors++;
          continue;
        }
      vector<Retune::Label> labels;
      if (!Retune::load_labels (replace_extension (sm, ".txt"), labels))
        {
          fprintf (stderr, "retune-dump: can't load labels for %s\n", sm.c_str());
          errors++;
          continue;
        }
      RetuneBench::PitchTrack track;
      if (!RetuneBench::front_end (audio, wav.samples(), labels, RetuneBench::Params().voicing, track))
        {
          fprintf (stderr, "retune-dump: pitch analysis failed for %s\n", sm.c_str());
          errors++;
          continue;
        }
      const string out = cache_dir + "/" + replace_extension (basename_of (sm), ".pitch");
      if (!RetuneBench::save_pitch (out, track))
        {
          fprintf (stderr, "retune-dump: can't write %s\n", out.c_str());
          errors++;
        }
    }
  return errors ? 1 : 0;
}

static int
cmd_retune (int argc, char **argv)
{
  const RetuneBench::Algorithm *algorithm = RetuneBench::find_algorithm (argv[2]);
  if (!algorithm)
    {
      fprintf (stderr, "retune-dump: unknown algorithm '%s' (see retune-dump list)\n", argv[2]);
      return 1;
    }
  const string cache_dir = argv[3], out_dir = argv[4];
  std::filesystem::create_directories (out_dir);

  vector<string> files;
  for (const auto& entry : std::filesystem::directory_iterator (cache_dir))
    if (entry.path().extension() == ".pitch")
      files.push_back (entry.path().string());
  std::sort (files.begin(), files.end());
  if (files.empty())
    {
      fprintf (stderr, "retune-dump: no .pitch files in %s\n", cache_dir.c_str());
      return 1;
    }
  int errors = 0;
  for (const auto& file : files)
    {
      RetuneBench::PitchTrack track;
      vector<Retune::Frame> frames;
      if (!RetuneBench::load_pitch (file, track))
        {
          fprintf (stderr, "retune-dump: can't load %s\n", file.c_str());
          errors++;
          continue;
        }
      if (!RetuneBench::to_frames (track, *algorithm, RetuneBench::Params(), frames))
        {
          fprintf (stderr, "retune-dump: algorithm failed on %s\n", file.c_str());
          errors++;
          continue;
        }
      const string out = out_dir + "/" + replace_extension (basename_of (file), ".retune");
      if (!Retune::save (out, frames, track.fundamental))
        {
          fprintf (stderr, "retune-dump: can't write %s\n", out.c_str());
          errors++;
        }
    }
  return errors ? 1 : 0;
}

int
main (int argc, char **argv)
{
  Main main (&argc, &argv);
  if (argc >= 4 && string (argv[1]) == "pitch")
    return cmd_pitch (argc, argv);
  if (argc == 5 && string (argv[1]) == "retune")
    return cmd_retune (argc, argv);
  if (argc == 2 && string (argv[1]) == "list")
    {
      for (const auto& [name, algo] : RetuneBench::algorithms())
        printf ("%s\n", name.c_str());
      return 0;
    }
  fprintf (stderr, "usage: retune-dump pitch <cache dir> <item.sm>...\n"
                   "       retune-dump retune <algorithm> <cache dir> <out dir>\n"
                   "       retune-dump list\n");
  return 1;
}
