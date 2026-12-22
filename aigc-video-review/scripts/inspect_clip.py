#!/usr/bin/env python3
"""本地读片。音视频流、片长和某处的真实帧时间，不输出自动结论。"""
from pathlib import Path
import argparse
import json
import math
import subprocess
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/"aigc-video"/"scripts"))
from extract_frames import find_tool

def inspect(src, where=None, window=0.4):
    tool = find_tool('ffprobe')
    if not tool:
        raise ValueError("本地未找到 ffprobe")
    if not src.is_file():
        raise ValueError("请给本地视频原件")
    src = src.resolve()
    def probe(*args):
        p = subprocess.run([tool, '-v', 'error', '-protocol_whitelist', 'file', *args,
                            '-of','json',str(src)], encoding="utf-8", errors="replace",
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=90)
        if p.returncode:
            raise ValueError(p.stderr.strip()[:450] or "无法读取片源")
        return json.loads(p.stdout)
    data = probe('-show_entries',
                 'format=duration,start_time:stream=index,codec_type,codec_name,start_time,duration,width,height,avg_frame_rate,r_frame_rate,sample_rate,channels:stream_disposition=attached_pic')
    stream = next((s for s in data.get('streams',[]) if s.get('codec_type')=='video' and not s.get('disposition',{}).get('attached_pic')),None)
    if stream is None:
        raise ValueError("没找到运动画面流")
    meta = data.get('format',{})
    data["audio_streams"] = sum(s.get("codec_type")=='audio' for s in data["streams"])
    data["limits"] = "只读流信息与位置。音轨存在不证明对白完整，帧时刻不证明切镜或效果。"
    if where is None:
        return data
    if not all(math.isfinite(v) for v in (where,window)) or where<0 or not 0<window<=10:
        raise ValueError("查找秒数须非负，窗口半宽大于 0 且不超过 10 秒")
    duration = float(meta.get('duration') or stream.get('duration') or 0)
    if duration and where > duration:
        raise ValueError("位置超出原件总长")
    zero = float(meta.get('start_time') or stream.get('start_time') or 0)
    lo,hi=max(0,where-window),where+window
    # 读取解码时间戳。用绝对结束点，避免从近端关键帧回退后遗漏目标。
    frames=probe('-select_streams',str(stream['index']),'-read_intervals',f'{lo+zero:.6f}%{hi+zero+0.25:.6f}',
                 '-show_entries','frame=best_effort_timestamp_time')
    secs=[round(float(f['best_effort_timestamp_time'])-zero,6)
          for f in frames.get('frames',[]) if 'best_effort_timestamp_time' in f]
    hits=[v for v in secs if lo-1e-6<=v<=hi+1e-6]
    if not hits:
        raise ValueError("该区间没有可核的显示时间，检查起点、是否有画面或放大窗口")
    data.update(clip_time=where, time_origin=zero, frame_times=hits, nearest=min(hits,key=lambda v:abs(v-where)))
    return data

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('file',type=Path)
    p.add_argument('--at',type=float)
    p.add_argument('--window',type=float,default=0.4)
    a=p.parse_args()
    print(json.dumps(inspect(a.file,a.at,a.window),ensure_ascii=False,indent=2))
if __name__=="__main__":
    try:
        main()
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        sys.exit("读片未完成　"+str(e))