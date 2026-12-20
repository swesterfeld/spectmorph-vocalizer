NOTE=$2
ST=$3
for i in ${1}_*_split.flac
do
  SEGMENT=${i%.flac}
  echo RETUNE_ALGORITHM=optimizer ../src/mkplan ../template.smplan "$SEGMENT.flac" "$SEGMENT.sm" "$SEGMENT.volume" "$NOTE" "$ST"
done
