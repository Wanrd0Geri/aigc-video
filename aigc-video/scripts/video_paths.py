"""稿件与检查留在源码外。允许隔离测试目录，拒写旧安装位和旧检查目录。"""
from pathlib import Path
from datetime import datetime
import os
import uuid

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT.parent
def local_path(value):
    dest = Path(value).expanduser()
    if not dest.is_absolute() or dest.is_symlink() or dest.resolve().is_relative_to(KIT):
        raise ValueError("本机记录和检查用包外绝对路径，不通过链接")
    return dest.resolve()

LOCAL = local_path(os.environ.get("AIGC_VIDEO_HOME") or Path.home()/".aigc-video-v2")
VERSION = next(row.split()[1] for row in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines() if row.startswith("## v"))

def safe_output(path):
    out = Path(path).expanduser().resolve()
    h = Path.home()
    against = [ROOT, KIT/"aigc-video-review", h/".aigc-video-gate",
               h/"Documents"/"Codex"/"aigc-video", h/"Documents"/"Codex"/"aigc-video-dev"]
    against += [h/v/"skills" for v in (".claude",".codex",".agents",".gemini")]
    for p in against:
        if out.is_relative_to(p.resolve()):
            raise ValueError("报告和临时文件不能写入旧安装位、旧检查目录或技能源文件，请另选隔离位置")
    return out

def gate_dir(arg=None):
    return safe_output(local_path(arg or os.environ.get("AIGC_GATE_DIR") or LOCAL / "检查"))

def report_path(arg=None):
    dest = safe_output(arg) if arg else gate_dir() / (datetime.now().strftime("%Y%m%d-%H%M%S-")+uuid.uuid4().hex[:10]+".json")
    if dest.exists():
        raise FileExistsError(f"报告已存在，请换新路径 {dest}")
    return dest

def reserve_json(path, obj):
    import json
    path=safe_output(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x',encoding='utf-8') as fp:
        json.dump(obj,fp,ensure_ascii=False,indent=2)
        fp.write('\n')
