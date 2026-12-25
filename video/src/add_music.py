"""把配樂加到影片（畫面不重新壓縮）。用法：python add_music.py 無聲.mp4 輸出.mp4

原曲 128 BPM，用重新取樣放慢成 120 BPM（1 拍 = 0.5 秒），換幕的整數秒都會落在拍點上。
放慢後：0–8 秒前奏、8–40 秒主節奏、40–56 秒間奏、56–72 秒主節奏與結尾。
影片 0–37 秒用原曲 3–40 秒（第 5 秒進主節奏），37–45 秒接 64–72 秒（跳過間奏）。
"""
import subprocess, sys
from pathlib import Path
import imageio_ffmpeg

SONG = Path(__file__).parent / "music" / "funky-house.wav"
X = 0.01  # 剪接處的交叉淡化秒數，避免爆音
graph = (
    "[1:a]aformat=channel_layouts=stereo,asetrate=44100*120/128,aresample=48000,asplit[p][q];"
    f"[p]atrim=3:{40 + X},asetpts=PTS-STARTPTS[a];[q]atrim=64:72,asetpts=PTS-STARTPTS[b];"
    f"[a][b]acrossfade=d={X}:c1=tri:c2=tri,volume=-9dB,alimiter=limit=0.8:level=0,"
    "afade=t=in:d=0.05,afade=t=out:st=44.4:d=0.6,atrim=0:45[m]"
)
subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-i", sys.argv[1], "-i", str(SONG),
                "-filter_complex", graph, "-map", "0:v", "-map", "[m]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
                "-movflags", "+faststart", sys.argv[2]], check=True)
