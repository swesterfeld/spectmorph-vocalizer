// Licensed GNU LGPL v2.1 or later: http://www.gnu.org/licenses/lgpl-2.1.html

/* Registry of retuning algorithms (see retunebench.hh for the interface).
 *
 * To add an algorithm: put it in its own header, include it here and add
 * one entry to algorithms(). It gets one Segment (sung pitch in cents relative
 * to the note, one value per frame, plus labels) and returns the output pitch
 * in cents for the same frames.
 */

#pragma once

#include "retunebench.hh"
#include "pitchmodel.hh"
#include "retuneoptimizer.hh"

#include <map>

namespace RetuneBench
{

inline const std::map<string, Algorithm>&
algorithms()
{
  static const std::map<string, Algorithm> algos = {
    /* references */
    { "none", [] (const Segment& seg) {        // sung pitch unchanged
        return SegmentResult { seg.pitch, {} };
      } },
    { "flatten", [] (const Segment& seg) {     // every frame exactly on the note
        return SegmentResult { vector<double> (seg.pitch.size(), 0.0), {} };
      } },

    /* candidates */
    { "optimizer", [] (const Segment& seg) { return RetuneOptimizer::retune (seg); } },
    { "modern", [] (const Segment& seg) {      // exact note level for microtonal music, natural wobble mostly kept
        RetuneOptimizer::Params p;
        p.strength = 50;
        p.response_ms = 400;
        return RetuneOptimizer::retune (seg, p);
      } },
    { "model", [] (const Segment& seg) {       // pitchmodel.hh: trend filter + robust offset + soft limits
        vector<double> w (seg.vowel.begin(), seg.vowel.end());
        auto res = PitchModel::retune (seg.pitch, w, seg.step_ms, PitchModel::Params());
        return SegmentResult { res.output, res.offset };
      } },
  };
  return algos;
}

inline const Algorithm *
find_algorithm (const string& name)
{
  auto it = algorithms().find (name);
  return it == algorithms().end() ? nullptr : &it->second;
}

}
