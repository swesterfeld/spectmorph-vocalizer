#!/bin/bash
# Test bench for retuning algorithms, see RETUNE-REQUIREMENTS.md.
#
#   ./retune-bench.sh pitch              run the pYIN front end on all items once (slow, cached)
#   ./retune-bench.sh run <algorithm>    retune all cached items and print the metrics (fast)
#   ./retune-bench.sh render <algorithm> render the listening set to wavs (plus "none" for A/B)
#
# Algorithms are registered in src/retunealgos.hh (src/retune-dump list).
# Data is read from $VOICE (read only); results go to $BENCH.

set -e

VOICE=${VOICE:-$HOME/src/spectmorph-vocalizer/voice}
BENCH=${BENCH:-$HOME/src/claude/retune-bench}
SM_PREFIX=${SM_PREFIX:-/usr/local/spectmorph}
export LD_LIBRARY_PATH=$SM_PREFIX/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}
export PATH=$SM_PREFIX/bin:$PATH
export PKG_CONFIG_PATH=$SM_PREFIX/lib/pkgconfig${PKG_CONFIG_PATH:+:$PKG_CONFIG_PATH}
JOBS=${JOBS:-$(nproc)}
TOP=$(cd "$(dirname "$0")" && pwd)

# listening set: singer item
LISTEN="sven 645 sven 007 sven 030 sven 383 sven 743 sven 353 sven 309
        claudia 017 claudia 400 claudia 343 claudia 335 claudia 152"

voice_dir()  { [ "$1" = sven ] && echo "$VOICE/sven-test" || echo "$VOICE/claudia-test"; }
item_base()  { [ "$1" = sven ] && echo "sven_items_50_$2_split" || echo "claudia_items_69_$2_split"; }
item_note()  { [ "$1" = sven ] && echo 50 || echo 69; }

# items to use: all of Sven, Claudia 001-450 (no labels above 450 yet); never insertions
items()
{
  if [ "$1" = sven ]; then
    ls "$VOICE"/sven-test/sven_items_50_*_split.sm
  else
    ls "$VOICE"/claudia-test/claudia_items_69_*_split.sm | awk -F_ '{ if ($4 + 0 <= 450) print }'
  fi
}

build()
{
  make -s -C "$TOP/src" mkplan retune-dump smscript
}

case "$1" in
  pitch)
    build
    for singer in sven claudia; do
      mkdir -p "$BENCH/pitch/$singer"
      echo "front end: $singer ($(items $singer | wc -l) items, $JOBS jobs)"
      items $singer | xargs -P "$JOBS" -n 20 "$TOP/src/retune-dump" pitch "$BENCH/pitch/$singer"
    done
    ;;
  run)
    [ -n "$2" ] || { echo "usage: $0 run <algorithm>"; exit 1; }
    build
    for singer in sven claudia; do
      [ -d "$BENCH/pitch/$singer" ] || { echo "no front end cache, run: $0 pitch"; exit 1; }
      out="$BENCH/out/$2/$singer"
      rm -rf "$out"
      "$TOP/src/retune-dump" retune "$2" "$BENCH/pitch/$singer" "$out"
      echo "===== $singer: $2"
      VOICE="$VOICE" python3 "$TOP/retune-eval.py" $singer "$out"
    done
    ;;
  render)
    [ -n "$2" ] || { echo "usage: $0 render <algorithm>"; exit 1; }
    build
    for algo in "$2" none; do
      dir="$BENCH/listen/$algo"
      mkdir -p "$dir"
      set -- $LISTEN
      while [ $# -ge 2 ]; do
        singer=$1 item=$2; shift 2
        base=$(item_base $singer $item)
        src=$(voice_dir $singer)
        work="$dir/work"
        mkdir -p "$work"
        cp "$src/$base.flac" "$src/$base.txt" "$work/"
        RETUNE_ALGORITHM=$algo "$TOP/src/mkplan" "$TOP/template.smplan" "$work/$base.flac" "$work/$base.sm" "$work/$base.volume" $(item_note $singer) > /dev/null
        (cd "$TOP" && python3 sm-to-wav.py "$work/$base.sm" $(item_note $singer) "$dir/${singer}_${item}.wav" > /dev/null)
        cp "$work/$base.retune" "$dir/${singer}_${item}.retune"
        echo "$dir/${singer}_${item}.wav"
      done
    done
    ;;
  *)
    sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
    exit 1
    ;;
esac
