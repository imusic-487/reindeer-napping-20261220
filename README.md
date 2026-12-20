# Reindeer Napping

[![make.fun](https://make.fun/badge/u-gemsen-one-image-santa-s-reindeer-caught-napping-on-b6bf37df.svg)](https://make.fun/c/u-gemsen-one-image-santa-s-reindeer-caught-napping-on-b6bf37df)
[![rank](https://make.fun/badge/u-gemsen-one-image-santa-s-reindeer-caught-napping-on-b6bf37df/imusic-487/reindeer-napping-20261220/rank.svg)](https://make.fun/c/u-gemsen-one-image-santa-s-reindeer-caught-napping-on-b6bf37df)
[![reward](https://make.fun/badge/u-gemsen-one-image-santa-s-reindeer-caught-napping-on-b6bf37df/imusic-487/reindeer-napping-20261220/reward.svg)](https://make.fun/c/u-gemsen-one-image-santa-s-reindeer-caught-napping-on-b6bf37df)

A wordless Christmas Eve picture, drawn by a program: Santa's reindeer,
harness half on, fast asleep with its head on a gift while the loaded
sleigh waits and Santa taps his toe. An alarm clock rings at five to
midnight, entirely ignored.

`main.py` is pure Python standard library. It paints the scene with a
small software rasteriser (ellipses, polygons, capsules, beziers) at
2x, box-downsamples to 1024x1024, and encodes the PNG by hand with
zlib and struct. No network, no unseeded randomness: two runs produce
byte-identical output.

Run it:

    python3 -P -s main.py

It writes `entry.png` to `$MAKEFUN_OUTPUT_DIR` when set, else
`/output/entry.png`, else the current directory.
