"""入口、版本和本地模板分开。这里只认文字约定，不代平台执行或评判声音。"""
from __future__ import annotations
import re
from difflib import SequenceMatcher

def profile(target):
    """未知入口或版本不套用相邻版。保留 target 原串供接稿核实。"""
    key = re.sub(r"[\s·/—_-]+", "", target or "").casefold()
    # 常见档位和分辨率仅用于识别资料，不据此推断参数受支持。
    key = re.sub(r"(?:480p|720p|1080p|4k)$","",key)
    key = re.sub(r"普通(?:版)?(?=happywan)","",key)
    match = re.fullmatch(r"(libtv|即梦(?:画布)?|火山方舟|方舟|阿里云(?:百炼)?|百炼)?"
                         r"(happywan|seedance2\.[56])?(flash|普通版?|标准版?)?", key)
    if match:
        channel, model, tier = match.groups()
        if tier and not model:
            return "", ""
        channel = {"即梦画布":"即梦","火山方舟":"方舟","libtv":"LibTV",
                   "阿里云":"百炼","阿里云百炼":"百炼"}.get(channel,channel or "")
        model = {"happywan":"HappyWan","seedance2.5":"Seedance 2.5","seedance2.6":"Seedance 2.6"}.get(model,"")
        if (channel=="LibTV" and model=="Seedance 2.5" or
            channel=="方舟" and not model.startswith("Seedance") or
            channel=="百炼" and model!="HappyWan"):
            return "", ""
        return channel, model
    if re.fullmatch(r"(?:可灵(?:ai)?|kling(?:ai)?)(?:4\.5(?:preview)?)?",key):
        return "", "可灵"
    return "", ""

def sections(target):
    channel, model = profile(target)
    names = []
    if channel=="LibTV":
        names.append(channel)
    if model:
        names.append("Seedance" if model.startswith("Seedance") else model)
    if channel=="即梦" and model in ("","Seedance 2.5") or not channel and model=="Seedance 2.5":
        names.append("即梦")
    return names

def local(target):
    return "即梦" in sections(target)

def sound_style(target):
    channel, model = profile(target)
    if model=="HappyWan":
        return "wan"
    if model.startswith("Seedance") or channel=="即梦":
        return "seed"
    return "generic" if target and target not in ("通用","未指定") else "old"

BRACES = re.compile(r"\{([^{}\n]*)\}")
QUOTES = re.compile(r'\{([^{}\n]*)\}|「([^「」\n]*)」|“([^“”\n]*)”|『([^『』\n]*)』|‘([^‘’\n]*)’|"([^"\n]*)"')
SPEECH = re.compile(r"(?:说(?:道|出)?|喊(?:道|出)?|问(?:道)?|答(?:道)?|[回说喊应]了?一[句声]|重复|开口|嘀咕|念|道|台词|低语|旁白|画外音|对白|耳语|吼|叫|唱|呢喃|轻声|低声|高声|OS|VO)[：:\s]*$",re.I)
TEXT = re.compile(r"(?:字幕|标题|标牌|招牌|字样|字卡|文字|白字|写着|写有|上写|印着|贴着|刻着|屏显|对白框)[：:\s]*$")

def quoted(text,style):
    """区分原话、引文与标记。外面的表演词不参与逐字比较。"""
    for m in QUOTES.finditer(text):
        word,mark = m[m.lastindex],m[0][0]
        lead = text[max(0,m.start()-60):m.start()].rsplit("\n",1)[-1].rstrip()
        cue = SPEECH.search(lead)
        if mark=="{":
            kind = "voice" if style in ("old","seed") or cue else "brace"
        elif TEXT.search(lead) or (not cue and re.match(r"[这那]?(?:[一二两三四五几\d]?个)?[字词]",text[m.end():m.end()+6])):
            kind = "text"
        elif style=="wan" and mark=="「":
            word = re.sub(r"<[^<>\n]+>", "",word)
            kind = "voice" if word.strip() else "sound"
        elif style=="wan" and mark=='"' and not cue:
            kind = "quote" if lead.endswith(("：",":")) else "text"
        elif cue or lead.endswith(("：",":")) or re.search(r"[。？！!?…]$",word):
            kind = "voice"
        else:
            kind = "quote"
        yield m,kind,word


def voices(text,target=None):
    """单稿能辨明的台词。比较两稿时用 voice_pair 保留换写前后的依据。"""
    return [w for _,kind,w in quoted(text,sound_style(target)) if kind=="voice"]


def voice_pair(old,new,previous=None,target=None):
    """任一版有发声依据，同一句换外层写法也跟着核。按整句、次序和次数比，不用子串抵账。"""
    groups = [list(quoted(t,sound_style(p))) for t,p in ((old,previous),(new,target))]
    words = {w for group in groups for _,kind,w in group if kind=="voice"}
    return tuple([w for _,kind,w in group if kind in ("voice","quote","brace") and w in words]
                 for group in groups)


def brace_changes(old,new,previous,target):
    """没有发声明示的花括号不擅自定性。只点出实际变动，含新增和整句删除。"""
    styles = sound_style(previous),sound_style(target)
    if not set(styles).intersection(("wan","generic")):
        return
    def parts(t,s):
        return [w for m,_,w in quoted(t,s) if m[0][0]=="{"]
    a,b = parts(old,styles[0]),parts(new,styles[1])
    if a==b:
        return
    for tag,i,j,k,l in SequenceMatcher(None,a,b,autojunk=False).get_opcodes():
        if tag=="equal":
            continue
        left,right = a[i:j],b[k:l]
        if styles==("wan","wan") and all(re.search(r"(?:声|响|鸣|音效|[声响]音)$",w.strip()) for w in left+right):
            continue
        show = lambda seq:"、".join("「"+w+"」" for w in seq) or "无"
        yield f"花括号内容有变　{show(left)} → {show(right)}。核原句、发声人和音效，按实际入口确认。"


def sound_notes(text,target,previous=None):
    style = sound_style(target)
    if previous and previous!=target and re.search(r'[{}「」<>【】"“”]',text):
        yield "换入口后逐项核谁说哪句话、音效、语气和字幕。保留原词，按实际入口核标记。"
    if style=="wan":
        if any(SPEECH.search(text[:m.start()].rsplit("\n",1)[-1]) for m in BRACES.finditer(text)):
            yield "HappyWan 百炼约定花括号表示音效。说话处出现花括号，核原词与说话人，台词可用「」。"
        if re.search(r'(?<!「)<[^<>\n]+>(?!」)',text):
            yield "HappyWan 的非语言发声与音效标记不同，核尖括号内是语气还是环境声。"
        if re.search(r'(?:说[：:\s]*|[：:]\s*)"',text):
            yield '百炼指南用英文双引号标字幕，核是否应为台词。'
    elif style=="generic" and BRACES.search(text):
        yield "此入口未核花括号含义。按原件确认台词、音效与字幕，不能只靠括号保护原话。"
    elif style=="seed" and re.search(r"「[^」\n]+」|\{(?:音效|环境声|门轴|脚步声)[^{}]*\}",text):
        yield "核是否沿用了别处的声音标记。方舟指南用花括号标台词、尖括号标音效。"


def for_search(text,target):
    """仅改检索用的文字，不动原句、正文或责任记录。"""
    style=sound_style(target)
    if style=="wan":
        text=BRACES.sub(lambda m:" 音效 "+m[1]+" ",text)
        text=re.sub(r"「([^「」\n]+)」",lambda m:(" 发声 " if re.sub(r"<[^<>\n]+>","",m[1]).strip()
                    else " 声音 ")+m[0],text)
    elif style=="generic":
        text=BRACES.sub(lambda m:" "+m[1]+" ",text)
    return text


def speech_views(text,target):
    """查找时排除字幕和举字。另留等长的可读文字，回看时照引原文。"""
    display,lookup,offset = [],[],0
    bailian = profile(target)[0]=="百炼"
    for m,kind,word in quoted(text,sound_style(target)):
        gap = text[offset:m.start()]
        entry = m[0][0]+word+m[0][-1]
        display.extend((gap,entry))
        skip = kind in ("text","sound") or (bailian and m[0][0] in '{"')
        lookup.extend((gap,"\0"*len(entry) if skip else entry))
        offset = m.end()
    return "".join(display)+text[offset:],"".join(lookup)+text[offset:]


def speech_text(text,target):
    return speech_views(text,target)[1]


def quote_positions(lookup,quotes,*,whole=()):
    """原话和发声人共用位置。重引原句时，优先定位镜内确有发声线索的那一次。"""
    spans,spoken = {},{}
    first = re.search(r"(?m)^[ \t]*(?:镜头[ \t]*\d|第[ \t]*\d+镜)",lookup)
    def hide(m):
        word,pos = m[m.lastindex],m.start()+1
        spans.setdefault(word,[]).append(pos)
        lead = lookup[max(0,m.start()-60):m.start()].rsplit("\n",1)[-1].rstrip()
        repeated = lookup.startswith(m[0],m.end()) or lookup.endswith(m[0],0,m.start())
        if (not first or pos>first.start()) and (SPEECH.search(lead) or lead.endswith(("：",":")) or repeated):
            spoken.setdefault(word,[]).append(pos)
        return "\0"*len(m[0])
    plain = QUOTES.sub(hide,lookup)
    offset = 0
    for q in quotes:
        hits,voices = spans.get(q,()),spoken.get(q,())
        need = quotes.count(q)
        positions = voices if len(voices)>=need else hits
        pos = next((i for i in positions if i>=offset),-1)
        if len(hits)<need:
            # 同一句有时带引号、有时不带。只在独立引语不足时按原序补找。
            alt = (plain if q in whole or hits else lookup).find(q,offset)
            if alt>=0 and (pos<0 or alt<pos):
                pos = alt
        yield q,pos,len(hits),len(voices)
        if pos>=0:
            offset = pos+len(q)
