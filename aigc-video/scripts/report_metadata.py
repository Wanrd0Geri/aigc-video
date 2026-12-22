"""仅表示检查器所处的技能版本，不证明它真被作者采用。"""
def report_metadata():
    from video_paths import VERSION, KIT
    meta={"report_version":1,"skill_version":VERSION,"workspace":"aigc-video"}
    if (KIT/"版本.json").is_file():
        import health
        try:
            meta['package_id']=health.compare_saved(KIT)['id']
        except (ValueError,OSError,KeyError,TypeError):
            meta['package_id']=None
            meta['package_note']="与清单不一致，先核对维护记录"
    return meta
