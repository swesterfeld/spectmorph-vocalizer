// Test spectral graphs with deterministic synthetic blocks (no decoder RNG).
#define main smscript_main
#include "../src/smscript.cc"
#undef main

#include <sys/wait.h>
#include <unistd.h>

static void
assert_equal (const RTAudioBlock& a, const RTAudioBlock& b)
{
  assert (a.freqs.size() == b.freqs.size());
  assert (a.mags.size() == b.mags.size());
  assert (a.noise.size() == b.noise.size());
  for (size_t i = 0; i < a.freqs.size(); i++)
    assert (a.freqs[i] == b.freqs[i]);
  for (size_t i = 0; i < a.mags.size(); i++)
    assert (a.mags[i] == b.mags[i]);
  for (size_t i = 0; i < a.noise.size(); i++)
    assert (a.noise[i] == b.noise[i]);
}

template<class F> static void
assert_invalid (F fn, const string& reason)
{
  FILE *errors = tmpfile();
  assert (errors);
  fflush (nullptr);
  pid_t child = fork();
  assert (child >= 0);
  if (child == 0)
    {
      if (dup2 (fileno (errors), STDERR_FILENO) < 0)
        _exit (2);
      fn();
      _exit (0);
    }
  int status = 0;
  assert (waitpid (child, &status, 0) == child);
  assert (WIFEXITED (status) && WEXITSTATUS (status) == 1);
  rewind (errors);
  string message;
  for (int c; (c = fgetc (errors)) != EOF; )
    message += char (c);
  assert (message == reason + "\n");
  fclose (errors);
}

int
main (int argc, char **argv)
{
  Main main (&argc, &argv);
  RTMemoryArea memory;
  FILE *frames = tmpfile();
  assert (frames);
  ScriptBlockSource source (48000, memory, frames);
  assert_invalid ([&] { source.require_output(); }, "process requires an output node");
  assert_invalid ([&] { source.set_output ("missing"); }, "unknown node: missing");
  assert_invalid ([&] { source.set_morph ("cycle", "cycle", "cycle", 0.5); }, "unknown node: cycle");

  // More than four sources: the renderer has no fixed slot layout or item limit.
  // Leave formant correction in its deterministic repitch mode.
  vector<AudioBlock> blocks;
  for (int i = 0; i < 8; i++)
    {
      AudioBlock block;
      block.freqs = { sm_freq2ifreq (1.0f), sm_freq2ifreq (2.0f) };
      block.mags = { sm_factor2idb (0.2f + i * 0.05f), sm_factor2idb (0.1f) };
      block.noise.assign (32, sm_factor2idb (0.01f * (i + 1)));
      blocks.push_back (block);
      source.set_audio_block ("s" + std::to_string (i), block, 1, 1);
    }
  source.set_output ("s0");
  RTAudioBlock single (&memory), expected_single (&memory);
  source.rt_audio_block (0, single);
  expected_single.assign (blocks[0]);
  assert_equal (single, expected_single);

  source.set_morph ("pair", "s0", "s1", 0);
  for (double weight : { 0.0, 0.3, 1.0 })
    {
      source.set_morph ("pair", "s0", "s1", weight);
      source.set_output ("pair");
      RTAudioBlock a (&memory), b (&memory), actual (&memory), expected (&memory);
      a.assign (blocks[0]); b.assign (blocks[1]);
      morph (expected, true, a, true, b, weight * 2 - 1, MorphUtils::MorphMode::DB_LINEAR);
      source.rt_audio_block (0, actual);
      assert_equal (actual, expected);
    }

  source.set_morph ("pair", "s0", "s1", 0.3);
  source.set_morph ("other", "s6", "s7", 0.6);
  // Both parents share the same pair. Its result must be available to both.
  source.set_morph ("left", "pair", "s2", 0.2);
  source.set_morph ("right", "pair", "other", 0.7);
  for (double weight : { 0.0, 0.4, 1.0 })
    {
      source.set_morph ("root", "left", "right", weight);
      source.set_output ("root");
      RTAudioBlock a (&memory), b (&memory), c (&memory), d (&memory), e (&memory);
      a.assign (blocks[0]); b.assign (blocks[1]); c.assign (blocks[2]);
      d.assign (blocks[6]); e.assign (blocks[7]);
      RTAudioBlock pair (&memory), other (&memory), left (&memory), right (&memory);
      RTAudioBlock expected (&memory), actual (&memory);
      morph (pair, true, a, true, b, -0.4, MorphUtils::MorphMode::DB_LINEAR);
      morph (other, true, d, true, e, 0.2, MorphUtils::MorphMode::DB_LINEAR);
      morph (left, true, pair, true, c, -0.6, MorphUtils::MorphMode::DB_LINEAR);
      morph (right, true, pair, true, other, 0.4, MorphUtils::MorphMode::DB_LINEAR);
      morph (expected, true, left, true, right, weight * 2 - 1, MorphUtils::MorphMode::DB_LINEAR);
      source.rt_audio_block (0, actual);
      assert_equal (actual, expected);
    }

  assert_invalid ([&] { source.set_morph ("bad", "s0", "missing", 0.5); }, "unknown node: missing");
  assert_invalid ([&] { source.set_morph ("bad", "s0", "s1", NAN); }, "morph weight must be between 0 and 1: bad");
  assert_invalid ([&] { source.set_morph ("bad", "s0", "s1", 1.1); }, "morph weight must be between 0 and 1: bad");
  assert_invalid ([&] { source.set_morph ("s0", "s1", "s2", 0.5); }, "cannot change node type or morph inputs: s0");
  assert_invalid ([&] { source.set_morph ("pair", "root", "s1", 0.5); }, "cannot change node type or morph inputs: pair");
  assert_invalid ([&] { source.set_audio_block ("pair", blocks[0], 1, 1); }, "seek cannot replace morph node: pair");
  assert_invalid ([&] { source.set_audio_block ("s0", blocks[0], 1, -1); }, "invalid source gain or pitch ratio: s0");

  // New source data and root selection must not reuse stale cached results.
  memory.free_all();
  source.set_audio_block ("s0", blocks[3], 1, 1);
  source.set_output ("s0");
  RTAudioBlock updated (&memory), expected_updated (&memory);
  source.rt_audio_block (0, updated);
  expected_updated.assign (blocks[3]);
  assert_equal (updated, expected_updated);

  source.set_audio_block ("s0", blocks[0], 1, 0);
  RTAudioBlock silent (&memory);
  source.rt_audio_block (0, silent);
  assert (silent.freqs.size() == 0 && silent.mags.size() == 0);
  assert (silent.noise.size() == blocks[0].noise.size());
  for (size_t i = 0; i < silent.noise.size(); i++)
    assert (silent.noise[i] == 0);
  // A silent source can still be morphed with a sounding source.
  source.set_morph ("pair", "s0", "s1", 0.5);
  source.set_output ("pair");
  RTAudioBlock mixed (&memory);
  source.rt_audio_block (0, mixed);
  assert (mixed.freqs.size() > 0);

  memory.free_all();
  ScriptBlockSource repitch (48000, memory, frames, FormantCorrection::MODE_REPITCH);
  repitch.retrigger (0, 440, 127);
  repitch.set_audio_block ("retuned", blocks[0], 1.5, 1, 2);
  repitch.set_output ("retuned");
  RTAudioBlock actual_retuned (&memory), expected_retuned (&memory);
  repitch.rt_audio_block (0, actual_retuned);
  expected_retuned.assign (blocks[0]);
  expected_retuned.freqs[0] = sm_freq2ifreq (2);
  expected_retuned.freqs[1] = sm_freq2ifreq (4);
  assert_equal (actual_retuned, expected_retuned);

  repitch.set_audio_block ("retuned", blocks[0], 1.5, 1);
  RTAudioBlock actual_unretuned (&memory), expected_unretuned (&memory);
  repitch.rt_audio_block (0, actual_unretuned);
  expected_unretuned.assign (blocks[0]);
  assert_equal (actual_unretuned, expected_unretuned);
  fclose (frames);
}
