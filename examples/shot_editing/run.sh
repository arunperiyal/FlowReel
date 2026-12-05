#!/bin/sh
# A shot made and changed with commands only, on a body made in code: no data, no editor.
# Usage: sh run.sh [DIR]   (default ./shot_editing_example). Frames go to DIR/frames/.
set -e
DIR=${1:-shot_editing_example}
FLOWREEL=${FLOWREEL:-flowreel}
mkdir -p "$DIR"
cd "$DIR"
$FLOWREEL project init --force >/dev/null
$FLOWREEL data import geometry --name grooved_cylinder --tag cylinder >/dev/null

$FLOWREEL shot new cylinder --force --layers geometry
$FLOWREEL shot set cylinder 'time={frozen: 0, frames: 12}' 'size=[640, 360]' lights=raking \
    'camera={fit: domain, direction_of: main}'
$FLOWREEL shot layer set cylinder geometry body=grooved_cylinder 'colour=#c8ccd0'
$FLOWREEL shot layer add cylinder outline bounds=domain 'colour=#8899aa' width=2 --at 0
$FLOWREEL shot layer list cylinder
$FLOWREEL shot show cylinder
$FLOWREEL shot list
$FLOWREEL shot preview shots/cylinder.yml --every 6
