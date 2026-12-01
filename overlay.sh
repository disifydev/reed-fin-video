#!/usr/bin/env bash
# Наложить плашку на ролик: ./overlay.sh ролик.mp4 итог.mp4 banner_v1.mov 4.0 21.5
# Каждое время — секунда, когда плашка появляется. Звук ролика на время плашки приглушается до 35 %.
set -euo pipefail
IN=$1; OUT=$2; BAN=$3; shift 3
[ $# -ge 1 ] || { echo "нужно хотя бы одно время"; exit 1; }
D=$(ffprobe -v error -show_entries format=duration -of csv=p=0 "$BAN")
HAS_A=$(ffprobe -v error -select_streams a -show_entries stream=index -of csv=p=0 "$IN" | head -1)
args=(-i "$IN"); n=1
for T in "$@"; do args+=(-i "$BAN"); n=$((n+1)); done
if [ -z "$HAS_A" ]; then args+=(-f lavfi -i "anullsrc=r=48000:cl=stereo"); BASEA="$n:a"; else BASEA="0:a"; fi
f=""; v="[0:v]"; duck=""; mix=""; i=1
for T in "$@"; do
  f+="[$i:v]setpts=PTS-STARTPTS+$T/TB[b$i];${v}[b$i]overlay=eof_action=pass:format=auto[v$i];"
  f+="[$i:a]aresample=48000,adelay=$(awk "BEGIN{printf \"%d\", $T*1000}"):all=1[a$i];"
  v="[v$i]"; mix+="[a$i]"
  duck+="${duck:+ + }between(t,$T,$T+$D)"
  i=$((i+1))
done
f+="[$BASEA]aresample=48000,volume='if($duck,0.35,1)':eval=frame[m];[m]${mix}amix=inputs=$i:duration=first:normalize=0,alimiter=limit=0.95[a]"
ffmpeg -v error -y "${args[@]}" -filter_complex "$f" -map "$v" -map "[a]" \
  -c:v libx264 -crf 18 -preset medium -pix_fmt yuv420p -c:a aac -b:a 192k -shortest -movflags +faststart "$OUT"
echo "готово: $OUT"
