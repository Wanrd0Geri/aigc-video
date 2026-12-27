#!/usr/bin/env python3
"""通用流程的离线复测。只在临时副本写虚构测试稿，既不调用模型，也不读正式会话。"""
from __future__ import annotations
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import health
import read
import scene
import shot_targets
from video_paths import KIT


class Common(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = TemporaryDirectory(prefix="video common ")
        cls.addClassCleanup(d.cleanup)
        cls.folder = Path(d.name).resolve()
        cls.kit = cls.folder / "离线副本"
        cls.root = cls.kit / health.NAMES[0]
        cls.records = cls.folder / ".aigc-video-v2"
        files = health.index(KIT)
        for file in files:
            target = cls.kit/file
            target.parent.mkdir(exist_ok=True,parents=True)
            shutil.copy2(KIT/file,target)
        meta = dict(format="aigc-video/2", id=health.sig(files),files=files)
        (cls.kit/health.MANIFEST).write_text(json.dumps(meta),encoding="utf-8")
        health.check_names(cls.kit)
        health.compare_saved(cls.kit)
        cls.env = dict(os.environ,HOME=str(cls.folder),USERPROFILE=str(cls.folder),
                       PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1")
        for key in ("PYTHONPATH","AIGC_VIDEO_HOME","AIGC_GATE_DIR","AIGC_SESSION_ID"):
            cls.env.pop(key,None)

    def tool(self, *args, script="scripts/video.py", ok=True, data=None, cwd=None):
        p = subprocess.run([sys.executable, "-B", "-X", "utf8", self.root/script, *map(str,args)],
                           input=data,encoding="utf8",capture_output=True,cwd=cwd or self.folder,
                           timeout=60,env=({**self.env,"AIGC_VIDEO_HOME":str(self.folder/"异机记录")} if (self.folder/"另一个助手") in (self.root/script).parents else self.env))
        self.assertEqual(p.returncode==0,ok,(args,p.stderr[:200],p.stdout[:200]))
        self.assertNotIn("Traceback",p.stderr)
        return p.stdout+p.stderr

    def draft(self,name,text):
        f=self.folder/name
        with f.open("xb") as out:
            out.write(text.encode("utf-8"))
        return f

    def test_feeling_and_method(self):
        # 只给感受，先有可用的判断。角色害怕不能自动替作者决定拍成打戏或惊吓。
        read_cmd = "scripts/read.py"
        body = read.methods()[read.INTENT].body
        for brief in ("越往后越替他捏一把汗。", "她没被拆穿，为什么我还是觉得差口气？",
                      "别把这场离别拍得伤感。", "希望像星期天睡醒一样。"):
            output = self.tool("--task","设计","--text",brief,script=read_cmd)
            self.assertIn(body,output)
            self.assertNotIn("【连招】",output)
            self.assertNotIn("可换拍法，未出片验证",output)
        for task in ("替字","审核","交接","操作"):
            self.assertNotIn(body,self.tool("--task",task,"--text","只换一个词",script=read_cmd))
        self.assertNotIn(body,self.tool("--task","分镜","--text","相机后退，空镜下着小雨。",script=read_cmd))
        example=read.parts("examples")[read.INTENT].body.split("\n",1)[1]
        self.assertIn(example,self.tool("观感","--examples",script=read_cmd))
        self.assertNotIn(example,self.tool("观感",script=read_cmd))

    def test_spoken_and_physical_context(self):
        for brief,include,exclude in [
                ("两人空手过招，不用特效。",("连招","受力"),("特效","对白")),
                ("还没过招就认出了他。",("反应",),("连招","受力")),
                ("别过招，门口两人无声对峙。",("同框",),("连招","受力")),
                ("球桌前双方过招。",(),("连招","受力")),
                ("桥上比武，两人各持一根长棍。",("连招","受力"),()),
                ("用木棍硬把对方逼退。",("连招","受力"),()),
                ("海浪把人逼退。",(),("连招","受力")),
                ("不比武，只拍他把木棍放下。",(),("连招","受力")),
                ("比武结束，两人并肩回家。",("同框",),("连招","受力")),
                ("战斗机掠过，两人还未战斗。",("同框",),("连招","受力")),
                ("她的战斗力下降了。",(),("连招","受力")),
                ("把心里的难过给压住了，却还是不敢开口。",("反应",),("受力",)),
                ("她压住想笑的冲动，还是没抬头。",("反应",),("受力",)),
                ("风声快压住独白了。",("声音",),("受力",)),
                ("她把哭腔压住，继续低声念信。",("声音",),("受力",)),
                ("别让配角的表演压住主角。",("反应",),("受力",)),
                ("纸袋倒了，压住一角的铁块也滑开了。",("受力",),()),
                ("字幕不要压住人脸。",("构图",),("受力",)),
                ("他压住重心，落回甲板。",("受力",),()),
                ("她手里的文件夹压住独白稿。",("受力",),()),
                ("她压住他的手低声说：“别开门。”",("受力",),()),
                ("她压住箱盖不敢出声。",("受力",),()),
                ("他闷哼一声被对方压住。",("受力",),()),
                ("他压住伤口笑了一下。",("受力",),()),
                ("她用指尖压住信上的两个字。",("受力",),()),
                ("她用手压住纸的上缘。",("受力",),()),
                ("她压住他的手沉声说：“别开门。”",("受力",),()),
                ("他闷哼两声被对方压住。",("受力",),()),
                ("她压住箱盖不做声。",("受力",),()),
                ("他压住胸口咳了两声。",("受力",),()),
                ("他压住心口笑了一下。",("受力",),()),
                ("她用手指压住信上的两个字。",("受力",),()),
                ("她用手压住画框上沿。",("受力",),()),
                ("他压住伤口说完最后一句台词。",("受力",),()),
                ("她压住箱盖听着外面的脚步声。",("受力",),()),
                ("哥哥压住他笑了起来。",("受力",),()),
                ("小男孩被哥哥压住哭了起来。",("受力",),()),
                ("病人情绪激动被护士压住肩膀。",("受力",),()),
                ("妖怪被金光压住，动弹不得。",("受力",),()),
                ("护士把纱布在他脸上轻轻压住。",("受力",),()),
                ("画掉下来，画框压住他的手背。",("受力",),()),
                ("他调大音量压住耳机。",("受力",),()),
                ("他忍着疼压住后腰。",("受力",),()),
                ("妖怪被金光压住，膝盖碰到石阶。",("受力",),()),
                ("她用书压住信上的两个字。",("受力",),()),
                ("他压住哭了一夜的同伴。",("受力",),()),
                ("他忍着疼痛被压住。",("受力",),()),
                ("他压住哭了一夜的同伴的肩。",("受力",),()),
                ("他把纸压住才听清急促的脚步声。",("受力",),()),
                ("她手指压住了画框上沿。",("受力",),()),
                ("伤口又渗血，他皱着眉头死死压住。",("受力",),()),
                ("血还在涌，他强忍疼痛死死压住。",("受力",),()),
                ("压板弹了一下，他屏住呼吸死死压住。",("受力",),()),
                ("妖怪让金光压住，动弹不得。",("受力",),()),
                ("铃一响，他伸手把电话压住。",("受力",),("声音","对白")),
                ("画掉下来，画框下沿压住他的手背。",("受力",),()),
                ("他双手把金光压住，手臂直抖。",("受力",),()),
                ("将军忍着疼痛压住。",("受力",),()),
                ("她把那句话压住。",("声音","对白"),("受力",)),
                ("他压住怒火往前走。",("反应",),("受力",)),
                ("她的背影压住画面左边近处。",("构图",),("受力",)),
                ("他压住画面右边的手。",("受力",),()),
                ("肩膀压住画面下半截。",("构图",),("受力",)),
                ("紫光压住了门上的金光。",("特效",),("受力",)),
                ("她压住怒意，继续签表格。",("反应",),("受力",)),
                ("她把火气压住，继续填表。",("反应",),("受力",)),
                ("她压住笑意，接着给客人找零。",("反应",),("受力",)),
                ("他将嘴角那点笑意硬生生地给压住。",("反应",),("受力",)),
                ("鼓声别压住她的台词。",("声音","对白"),("受力",)),
                ("雨声压住了她最后一句台词。",("声音","对白"),("受力",)),
                ("别让配乐把后半句都给压住。",("声音","对白"),("受力",)),
                ("远处警笛压住了马蹄声。",("声音",),("受力",)),
                ("尾句台词不能被鼓声压住。",("声音","对白"),("受力",)),
                ("把墙上的高光稍微压住。",("氛围",),("受力",)),
                ("画面上沿压住他的头了。",("构图",),("受力",)),
                ("演员靠气场压住全场。",("观感",),("受力",)),
                ("她用膝盖压住箱盖。",("受力",),("反应",)),
                ("她压住怒火，用杯子压住纸角。",("反应","受力"),()),
                ("她用手压住台词本。",("受力",),("声音",)),
                ("他把音量键死死压住。",("受力",),("声音",)),
                ("她压住笑着的对手。",("受力",),()),
                ("他压住她的手腕的时候她笑了。",("反应","受力"),()),
                ("场边的观众等球员出场。",(),("观感",)),
                ("场边观众比刚才多，一镜到底。",("运动",),("观感",)),
                ("观众比他先认出是谁。",("观感","反应"),()),
                ("他终于找到防守空当，挤进去。",("连招","受力"),()),
                ("只有司机一句「再坐会儿。」",("对白","反应"),()),
                ("路牌上只有一句「请慢行」。",(),("对白",)),
                ("墙上只留一句「明天见」。",(),("对白",)),
                ("这座山好压人，给我几个想法。",(),("同框",))]:
            with self.subTest(brief=brief):
                chosen=read.selected([],brief)
                for k in include:
                    self.assertIn(read.methods()[k].body,chosen)
                for k in exclude:
                    self.assertNotIn(read.methods()[k].body,chosen)

    def test_readonly_goal_to_review(self):
        # 分镜不建任务、不传批准。写稿能重用读过的判断，未定手段不进入要求。
        note="让观众比他早知道那个人回来了"
        review="1-2:"+note
        idea="先给听见脚步的后景反应"
        inputs=["--text","等人回来。","--goal",review,"--topic",idea]
        board=self.tool("--task","分镜",*inputs,script="scripts/read.py")
        self.assertEqual(board.count(review),1)
        self.assertNotIn("finish",board)
        self.assertFalse((self.records/"任务"/"雨夜").exists())
        seen=re.search(r"--seen ([0-9a-f.]+)",board)[1]
        job=self.tool("start","雨夜",*inputs,"--seen",seen)
        self.assertEqual(job.count(review),1)
        self.assertNotIn(read.methods()["反应"].body,job)
        self.assertIn(read.methods()["反应"].body,self.tool("show","雨夜"))
        draft=self.draft("雨夜.txt","镜头1：玻璃上，熟悉的围巾掠过。\n镜头2：他背着门继续拿书。")
        report=json.loads(self.tool("finish","雨夜","--prompt",draft,"--json"))
        self.assertTrue(report["ready"])
        self.assertEqual(report["goals"],[review])
        goals=self.tool("show","雨夜","--goals")
        self.assertIn(review,goals)
        self.assertNotIn(idea,goals)
        self.assertEqual((self.records/"稿件/雨夜.txt").read_bytes(),draft.read_bytes())
        carry=self.tool("start","窗前","--from","雨夜","--text","只改第2镜","--shots","2")
        self.assertIn(note,carry)
        self.assertNotIn(idea,carry)

    def test_intent_keeps_underlying_actions(self):
        # 只改观感不能让整篇重写丢掉旧稿事实。明确的局改也不能把远处的戏带进来。
        old=self.draft("门厅.txt","镜头1：甲挥拳，乙格挡。\n镜头2：两个人分开。\n镜头3：屋内，老人开口说「回来啦」。")
        common=["--parent",old,"--text","整段都太平了，想换一种观感。"]
        full=self.tool("start","门厅全",*common)
        for name in ("连招","对白",read.INTENT):
            self.assertIn(read.methods()[name].body,full)
        local=self.tool("start","门厅局",*common,"--shots","3")
        self.assertIn(read.methods()["对白"].body,local)
        self.assertNotIn(read.methods()["连招"].body,local)
        test=self.tool("start","亮灯","--text","空镜。只拍灯亮。")
        self.assertNotIn("【观感】",test)
        text=self.draft("亮灯.txt","镜头1：灯光让人觉得暖和。")
        r=json.loads(self.tool("finish","亮灯","--prompt",text,"--json"))
        self.assertNotIn(read.INTENT,[a["name"] for a in r["draft_focus"]])

    def test_cues(self):
        for line, yes, no in [
            ("清了两下嗓子，她手中的笔停了一下。",("反应","声音"),("对白",)),
            ("门铃响了。小孩的手一滞。",("声音","反应"),()),
            ("空镜。风声停了，窗帘落下。",("声音","氛围"),("反应",)),
            ("手持镜头推近一半停下。",("运动",),("反应",)),
            ("只改镜头4，别改第4镜的对白。",("对白","反应"),("剪接",)),
            ("镜头4蓄力，第5镜硬顶回来。",("受力","剪接"),()),
            ("压板压到样件，压板被顶出凹坑。不加人物、发光、碎屑、台词、字幕、音乐。",
             ("受力",), ("反应","特效","对白","声音")),
            ("不加对白。另一句心声要清楚。",("对白","声音"),()),
            ("近处的司机继续开车，远处的人悄悄把手放下。",("同框",),()),
            ("长廊近处的车站，远端有路人。",("同框",),()),
            ("人物在画面最右边，左半边空着。",("构图",),("对白",)),
            ("右脚踩空，腰被拽了回来。",("受力",),("对白",)),
            ("两名接力队员，伸手没碰到棒。一镜到底。",("同框","受力"),("剪接",)),
            ("两个接力队员，伸手没碰到棒。一镜到底。",("同框","受力"),("剪接",)),
            ("用两个镜头拍同一个演员出门。",("剪接",),("同框",)),
            ("分两个镜头，先看堤岸，后看空船。",("剪接",),("对白",)),
            ("两镜，一个慢瞬间。无字幕、对白或解说。",("剪接","变速"),("对白","声音")),
            ("只改第 12 镜，其他别动。",(),("剪接",)),
            ("柜台上放两个镜子，拍静物。",("氛围",),("剪接",))]:
            s=self.tool("--text",line,script="scripts/read.py")
            for tag in yes:
                self.assertIn("【"+tag+"】",s)
            for tag in no:
                self.assertNotIn("【"+tag+"】",s)

    def test_order(self):
        first="镜头1：靠墙站住。\r\n"
        before=self.draft("父稿.txt",first+"镜头2：水滴落下，他才抬头。\n")
        bad=self.draft("反过来.txt","镜头2：他抬头，水滴落下。")
        fine=self.draft("小改.txt","镜头2：水滴落下，他慢慢抬头。")
        self.tool("start","甲","--parent",before,"--shots","2","--partial",
                  "--text","改第二镜","--goal","先看水再看人","--order","2:水滴落下>抬头")
        self.assertIn("颠倒",self.tool("finish","甲","--prompt",bad,ok=False))
        self.assertFalse((self.records/"稿件/甲.txt").exists())
        self.tool("finish","甲","--prompt",fine,cwd=self.root)
        merged=self.records/"任务/甲/合回.txt"
        self.assertTrue(merged.read_bytes().startswith(first.encode()))
        self.assertIn("先看水",self.tool("show","甲","--goals"))
        for name,args in [("乙",["--from","甲"]),("丙",["--parent",self.records/"稿件/甲.txt"])]:
            self.tool("start",name,*args,"--shots","2","--partial","--text","微调")
            self.assertIn("颠倒",self.tool("finish",name,"--prompt",bad,ok=False))
        self.tool("start","乙二","--from","甲","--text","改第一镜","--shots","1","--partial")
        self.assertIn("越权",self.tool("finish","乙二","--prompt",fine,ok=False))
        self.assertIn("依据",self.tool("start","新意","--from","甲","--text","改先后","--reset","order",ok=False))
        self.tool("start","新意","--from","甲","--text","改第二镜","--shots","2","--partial",
                  "--reset","order","--reset","goal","--because","已改为先看人后见水")
        self.tool("finish","新意","--prompt",bad)
        self.tool("verify","甲")

    def test_new_dialogue_boundaries(self):
        self.tool("start","整句","--text","两句原话按序说","--quote","开门。","--quote","好。","--speaker","1:店员")
        good="镜头1：路人说“不开门。”店员说“开门。”顾客说“好。”"
        for i,body in enumerate((good.replace("“开门。”","“别开门。”"),
                                 good.replace("“开门。”","“开门。快！”"),
                                 good+"顾客说“好。”",good.replace("店员说“开门。”","")+"店员说“开门。”")):
            r=self.tool("finish","整句","--prompt",self.draft(f"错句{i}.txt",body),"--preview",ok=False)
            self.assertIn("原话",r)
        self.tool("finish","整句","--prompt",self.draft("整句.txt",good+"字幕：“好。”"))
        self.tool("verify","整句")
        self.tool("start","混写","--text","原话说两次","--quote","好。","--quote","好。")
        mixed=self.draft("混写.txt","镜头1：店员说“好。”顾客说，好。")
        self.assertIn("人工核对整句",self.tool("finish","混写","--prompt",mixed,"--preview"))

    def test_operation_speaker(self):
        self.tool("start","操作原话","--task","操作","--target","百炼 HappyWan","--text","保留门卫对白",
                  "--quote","到了。","--speaker","1:门卫")
        args=("finish","操作原话","--prompt")
        other=self.draft("他人.txt","镜头1：来客说「到了。」")
        self.assertIn("发声人",self.tool(*args,other,"--preview",ok=False))
        effect=self.draft("音效.txt","镜头1：门卫：{到了。}")
        self.assertIn("原话",self.tool(*args,effect,"--preview",ok=False))
        self.tool(*args,self.draft("本人.txt","镜头1：门卫说「<换气>到了。」{门响}"))

    def test_reference_windows(self):
        self.tool("start","逐镜对照","--text","按交接卡拍两镜","--target","LibTV HappyWan",
                  "--mode","白模","--total","8","--timeline","--shot-seconds","3,5")
        for cut in (5,3):
            f=self.draft(f"对照{cut}.txt",f"镜头1（0-{cut}秒）：门开。源片区间12-20秒。\n镜头2（{cut}-8秒）：门关。")
            msg=self.tool("finish","逐镜对照","--prompt",f,ok=cut==3)
            if cut==5:
                self.assertIn("交接卡",msg)
                self.assertFalse((self.records/"稿件/逐镜对照.txt").exists())
        self.tool("verify","逐镜对照")

    def test_mention_or_speech(self):
        self.tool("start","引述","--text","师弟只喊一次，她听清才变招","--quote","师姐。","--speaker","1:师弟")
        def check(name,body,ok=True):
            return self.tool("finish","引述","--preview","--prompt",self.draft(name,body),ok=ok)
        line="镜头1：师弟喊“师姐。”"
        check("听者",line+"\n镜头2：她听清“师姐。”才变招。")
        check("总述","声音：对白“师姐。”\n"+line)
        check("信上","镜头1：信上写：“师姐。”师弟喊“师姐。”")
        self.assertIn("原话",check("多喊",line+"他又喊“师姐。”",False))
        self.assertIn("发声人",check("他人","声音：对白“师姐。”\n镜头1：旅客喊“师姐。”",False))
        check("信上引用",line+"画面下方浮现白字“师姐。”")

    def test_added_quote(self):
        p=self.draft("无对白","镜头1：她推门。")
        self.tool("start","新台词","--parent",p,"--text","加原话","--voice-authorized","--quote","多谢。")
        for s in ("不多谢。","多谢。等我。","多谢。"):
            f=self.draft("加词"+s,"镜头1：她推门说“"+s+"”")
            self.tool("finish","新台词","--prompt",f,"--preview",ok=s=="多谢。")

    def test_untouched_bailian(self):
        for mark in ('{到了。}','"到了。"'):
            name="旧音效" if mark[0]=="{" else "旧字幕"
            p=self.draft(name+"底","镜头1：门开。\n镜头2：门卫说"+mark)
            self.tool("start",name,"--parent",p,"--target","百炼 HappyWan","--quote","到了。",
                      "--text","只改开门","--shots","1","--partial")
            s=self.tool("finish",name,"--prompt",self.draft(name+"改","镜头1：门慢慢打开。"))
            self.assertIn("百炼",s)
            self.assertTrue((self.records/"任务"/name/"合回.txt").read_text(encoding="utf8").endswith(mark))

    def test_whitebox_ceil(self):
        for name,mode,cut,total,ok in (("进位","白模",4,9,True),("少算","白模",4,8,False),
                                       ("对调","白模",5,9,False),("精确","白模",3.96,8,True),
                                       ("非白模","默认",4,9,False)):
            self.tool("start",name,"--text","两镜按卡片","--mode",mode,"--total",str(total),
                      "--timeline","--shot-seconds","3.96,4.04")
            f=self.draft(name+"稿",f"镜头1（0-{cut}秒）：门开。\n镜头2（{cut}-{total}秒）：门关。")
            self.tool("finish",name,"--prompt",f,"--preview",ok=ok)
        self.tool("start","源片区间","--text","只参考素材片段","--shot-seconds","3,5","--labels","视频1")
        f=self.draft("源片范围","镜头1（12-20秒）：照视频1这一段走。\n镜头2（30-33秒）：照视频1这一段走。")
        self.assertIn("源片区间",self.tool("finish","源片区间","--prompt",f,"--preview"))

    def test_voice_and_motion(self):
        a="镜头1：店员说“等等。”他放下杯子。"
        b="镜头2：顾客说“等等。”店员停手。门又合上。"
        self.tool("start","两句","--text","不改两人的台词，听完要有回应",
                  "--quote","等等。","--quote","等等。","--speaker","1:店员",
                  "--speaker","2:顾客","--goal","2:女方听完才停手")
        self.tool("finish","两句","--prompt",self.draft("两句.txt",a+"\n"+b))
        for name,b2,hint in [("开口人",b.replace("顾客说","店员说"),"发声人"),
                             ("漏反应",b.replace("店员停手。",""),"--checked"),
                             ("放轻",b.replace("顾客说","顾客低声说"),"")]:
            self.tool("start",name,"--from","两句","--text","话说轻些","--shots","2")
            status=self.tool("finish",name,"--patch",self.draft(name+".txt",b2),ok=not hint)
            self.assertIn(hint,status)

    def test_kept_dialogue_and_deleted_action(self):
        base="镜头1：她慢慢收起伞。门卫说「请进。」她把水珠抹掉。门卫让开。"
        parent=self.draft("过门.txt",base)
        for name,row,expect in [
            ("前加",base.replace("请进","快请进"),"独立引语"),
            ("后加",base.replace("请进。","请进。还有人吗？"),"独立引语"),
            ("又说",base+"门卫说“请进。”","独立引语"),
            ("只改引号",base.replace("「请进。」","“请进。”"),""),
            ("简写",base.replace("慢慢","轻轻"),""),
            ("兼删",base.replace("慢慢","轻轻").replace("她把水珠抹掉。",""),"水珠"),
        ]:
            self.tool("start",name,"--parent",parent,"--shots","1","--text","动作轻些",
                      "--quote","请进。","--goal","1:让人认出她很小心")
            result=self.tool("finish",name,"--patch",self.draft(name+".txt",row),ok=not expect)
            self.assertIn(expect,result)

    def test_move_intact(self):
        a="镜头1（0-4秒）：她拿起杯子。杯子落地。"
        b="镜头2（4-10秒）：他试着推门。店员回头。"
        old=self.draft("换位前.txt",a+"\n"+b)
        new=b.replace("2（4-10","1（0-6")+"\n"+a.replace("1（0-4","2（6-10")
        self.tool("start","换位","--parent",old,"--text","两镜对调，原文不变","--reorder","2,1")
        for name,txt in [("换漏",new.replace("店员回头。","")),
                         ("换短",new.replace("0-6","0-5").replace("6-10","5-10"))]:
            self.tool("finish","换位","--prompt",self.draft(name+".txt",txt),ok=False)
        self.tool("finish","换位","--prompt",self.draft("换后.txt",new))

    def test_moving_dialogue(self):
        h="传来{早上好。}\n"
        a="镜头1：店员说{请进。}"
        b="镜头2：来客说{打扰。}"
        cut="画外有人说{有人吗？}\n"
        old=self.draft("调前.txt",h+a+"\n"+cut+b)
        new=h+b.replace("镜头2","镜头1")+"\n"+cut+a.replace("镜头1","镜头2")
        self.tool("start","调对白","--parent",old,"--text","只交换两镜","--reorder","2,1")
        self.tool("finish","调对白","--prompt",self.draft("错字.txt",new.replace("请进","请坐")),ok=False)
        self.tool("finish","调对白","--prompt",self.draft("调后.txt",new))
        self.assertIn("--goals",self.tool("show","调对白"))
        self.tool("start","未明调序","--parent",old,"--text","照原稿修改")
        self.assertIn("原有花括号",self.tool("finish","未明调序","--prompt",self.folder/"调后.txt",ok=False))

    def test_task_platform(self):
        for target in ("libtv","LibTV HappyWAN","LibTV Seedance 2.6"):
            self.assertIn("已试组合",read.platform(target))
            self.assertEqual(read.platform_name(target),target)
        self.assertIn("方舟",read.platform("Seedance 2.6"))
        self.assertNotIn("已试组合",read.platform("Seedance 2.6"))
        for target in ("Seedance 2.7","LibTV 未知版","LibTV Seedance 2.5"):
            self.assertIn("没查到",read.platform(target))
            self.assertNotIn("已试组合",read.platform(target))

    def test_exact_api_reading(self):
        import platform_rules as pr
        for name, mark in (("可灵 4.5 Preview API","refer_image"), ("Kling 4.5 Preview API","@image_1"),
                           ("可灵 4.5 Preview 官方图生 API","first_frame"), ("可灵 4.5 Preview 图生 API","last_frame"),
                           ("可灵 4.5 Preview 官方文生 API","prompt"), ("百炼 HappyWan API","reference_video"),
                           ("阿里云百炼 HappyWan API","ratio=adaptive")):
            with self.subTest(name=name):
                self.assertIn(mark, read.platform(name))
                self.assertEqual(read.platform_name(name),name)
                self.assertEqual(pr.sound_style(name),"generic")
                self.assertFalse(pr.local(name))
        for name in ("可灵 4.0 API","可灵 4.5 API","Kling 4.5 Preview Studio API","LibTV 可灵 4.5 Preview API",
                     "HappyWan API","LibTV HappyWan API","百炼 HappyWan Prime API","即梦 HappyWan API",
                     "可灵 4.5 Preview 8K API","可灵 4.5 Preview 720p API"):
            self.assertIn("没查到",read.platform(name))

    def test_extension_identifies_source(self):
        import check_prompt as cp
        for command in ("向后延长视频1","续写视频1","延续视频1","在@视频1的基础上续写5秒",
                        "只参考视频2的风格，向后延长视频1","将视频11向前延长，视频1只作参考",
                        "参考视频1的内容，向后延长。视频1是需要向后延长的原视频",
                        "视频1为母版，参考视频2的运镜，向后延长","原片为视频1，向后延长",
                        "将视频1的结尾向后延长","视频2仅供参考，视频1向后续写",
                        "向后延长原视频1，视频2仅作辅助参考","向前延长视频1，视频1只作为原片",
                        "将视频1的画面向后延长5秒","延长视频1，向后延长5秒","从视频1最后一帧向后延长5秒",
                        "向后延长【视频1】，新增5秒","向后延长视频1 5秒","向后延长视频1 画风不变",
                        "向后延长视频1，延续视频2的光线","向后延长视频1，末尾接上视频2的首帧",
                        "参考@视频1的内容，延长视频5s向后延长","以视频1为基础向后延长","延续视频1的故事",
                        "向后延长视频1，视频1也作服装参考","请别续写视频2，续写视频1",
                        "视频1仅用于向后延长","不修改视频1原有内容，向后延长",
                        "视频1用于向后延长，视频2用于运镜","向后延长原片视频1，视频2用于运镜",
                        "向后延长视频1，但不要延长视频2","向后延长视频1。视频1只提供身份、场景和机位的延长边界。",
                        "延续视频1的动作，新增5秒","延续视频1中的剧情，新增5秒","向后延长“视频1”，新增5秒",
                        "向后延长视频1，新增5秒。视频1仅负责值夜人的身份、服装和机位的延长边界。",
                        "向后延长视频1，新增5秒。视频2用于延长部分的运镜参考。",
                        "向后延长视频1，新增5秒，画风延续视频2。",
                        "向后延长视频1，末尾停在视频2的首帧","向后延长视频1，延长到15秒",
                        "以视频1为基础，向后延长","向后延长视频1，视频1作为原片兼做服装参考"):
            with self.subTest(command=command):
                self.assertFalse(cp.extension_source_issue(command))
        for command in ("向后延长","视频2只作风格参考，向后延长","只参考@视频2的运镜，向后延长",
                        "视频2只作风格参考，向后延长视频2","向后延长视频1，视频2是母版",
                        "向后延长视频1和视频2","向前延长视频5秒","延续视频2的画风，向后延长",
                        "视频1为原片，延续视频2的构图","向后延长视频1，原片为视频2","只参考视频2的风格，请勿向后延长视频2",
                        "视频1仅为参考，向前延长视频1","参考视频2的运镜，延续视频1的灯光",
                        "向后延长，末尾接上视频2的首帧","只参考视频2的内容，向后延长","向后延长视频5 s",
                        "参考视频2的声音，向后延长","向后延长，视频1，视频2","向后延长视频1，视频1仅做参考",
                        "按视频2的画风，向后延长","视频2只负责运镜，向后延长","视频2用于服装，向后延长",
                        "向后延长视频1，视频2也是原片","向后延长视频1，视频2也要向后延长",
                        "只参考视频1和视频2的风格，向后延长","辅助片视频2用于运镜，向后延长",
                        "借视频2的运镜，向后延长","人声用视频2的，向后延长","向后延长视频5-8秒",
                        "向后延长，新增5秒。视频2用于延长部分的运镜参考。",
                        "向后延长，画风延续视频2","向后延长，末尾停在视频2的首帧",
                        "向后延长视频1，视频1只负责运镜参考","向后延长视频1，视频2用于向后延长",
                        "他说“向后延长视频1”","向后延长，他说“视频1”","向后延长，台词{视频1}"):
            with self.subTest(command=command):
                self.assertTrue(cp.extension_source_issue(command))
        self.assertEqual(cp.infer_task_from_text("情节：视频1是原视频。"+cp.EXTEND_CONSTRAINT),"延长")
        self.assertEqual(cp.infer_task_from_text("情节：参考视频1的运镜。"),"生成")
        self.assertEqual(cp.infer_task_from_text("情节：编辑视频1，参考视频2的运镜。"),"编辑")
        self.assertEqual(cp.infer_task_from_text("情节：编辑视频1，延续视频2的画风。"),"编辑")
        self.assertEqual(cp.infer_task_from_text("情节：延续视频11的光线。"),"生成")
        self.assertEqual(cp.infer_task_from_text("情节：画风延续视频2。"),"生成")
        self.assertEqual(cp.infer_task_from_text("情节：编辑视频1，运镜延续 @视频2。"),"编辑")
        self.assertIn("分开写",cp.extension_source_issue("向后延长视频1到15秒"))
        checks=[]
        self.assertFalse(cp.extension_source_issue("向后延长视频11，光线延续视频2",checked=checks))
        self.assertIn("原片为视频11","".join(checks))
        self.assertEqual(cp.infer_task_from_text("情节：延续视频1中的剧情，新增5秒。"),"延长")
        notices=[]
        self.assertFalse(cp.extension_source_issue("视频1，向后延长",notices))
        self.assertIn("没直接点明原片","".join(notices))
        self.assertEqual(cp.infer_task_from_text("情节：无缝衔接视频1和视频2。"),"衔接")

    def test_extension_labels(self):
        import check_prompt as cp
        command="参考@视频1的内容，延长视频5s向后延长。"
        text=("主体：值夜人穿蓝衣。\n场景：走廊。\n风格：自然光。\n情节：\n"+command+cp.EXTEND_CONSTRAINT+
              "。\n镜头1（0-5秒）：中景，值夜人停下脚步，回头朝门口望去。\n全片不添加BGM，不添加字幕。\n")
        draft=self.draft("延长秒数.txt",text)
        for name,labels,ok in (("秒数","视频1",True),("多报","视频1,视频5",False)):
            self.tool("start",name,"--task","操作","--text","延长五秒","--target","即梦 Seedance 2.5",
                      "--labels",labels,"--operation","延长","--total","5","--count","1")
            report=json.loads(self.tool("finish",name,"--prompt",draft,"--preview","--json",ok=ok))
            self.assertEqual(report["legacy"]["stats"]["labels_used"],["视频1"])
            self.assertEqual(report["can_finish"],ok)
        same=self.draft("同号参考.txt",text.replace(command,command+"视频5只作参考。"))
        self.tool("start","同号","--task","操作","--text","延长五秒","--target","即梦 Seedance 2.5")
        result=json.loads(self.tool("finish","同号","--prompt",same,"--preview","--json"))
        self.assertEqual(result["legacy"]["stats"]["labels_used"],["视频1","视频5"])
        self.assertIn("未提供素材集合","".join(result["warnings"]))
        self.assertNotIn("绑定了 2 次","".join(result["warnings"]))
        self.assertEqual(cp.label_scan_text(text,"编辑"),text)
        self.assertEqual(cp.label_scan_text(text,"通用"),text)
        for cmd in ("向后延长视频5 5秒。","向后延长视频1，视频5只作参考。","他说“延长视频5s”。"):
            self.assertEqual(cp.label_scan_text(text.replace(command,cmd),"延长"),text.replace(command,cmd))

    def test_asset_digest(self):
        import hashlib
        asset = self.draft("参考原件.dat", "分块"*400000)
        digest = hashlib.sha256(asset.read_bytes()).hexdigest()
        parent = self.draft("底本.txt","镜头1：窗外的树。")
        s = self.tool("start", "核素材", "--text", "改风向", "--asset", asset,
                      "--parent", parent, "--shots", "1")
        self.assertIn(digest[:16], s)
        asset.write_text("新资料", encoding="utf-8")
        self.tool("show", "核素材", "--more", "1", ok=False)

    def test_sources_and_scope(self):
        f=self.draft("台词.txt","镜头1：她说{再见}。")
        asset=self.draft("素材.txt","参考")
        other=self.draft("改变.txt","镜头1：她说{谢谢}。")
        self.tool("start","台词","--parent",f,"--text","改词","--asset",asset,"--voice-authorized")
        self.tool("finish","台词","--prompt",other)
        self.tool("start","后续","--from","台词","--text","调表演")
        self.assertIn("台词",self.tool("finish","后续","--prompt",f,ok=False))
        asset.write_text("参考换了",encoding="utf-8")
        self.assertIn("变化",self.tool("finish","后续","--prompt",other,ok=False))
        self.assertIn("继承",self.tool("start","再次","--from","台词","--text","调表演",ok=False))
        self.tool("verify","台词",ok=False)

    def test_proof(self):
        draft=self.draft("原样.txt","脚步声近了，门没开。")
        self.tool("start","门 外","--text","压迫感","--goal","要能感到门外有人")
        self.tool("finish","门 外","--prompt",draft)
        self.tool("finish","门 外","--prompt",draft,ok=False)
        self.tool("verify","门 外")
        artifact=self.records/"稿件/门 外.txt"
        for good in (True,False):
            if not good:
                artifact.write_text("换掉了。",encoding="utf8")
                self.tool("verify","门 外",ok=False)
            msg="[交付]("+artifact.as_uri()+")"
            out=self.tool(script="hooks/codex_stop_adapter.py",data=json.dumps({"last_assistant_message":msg}))
            self.assertEqual(json.loads(out).get("decision")=="block",not good)
            transcript=self.draft("消息"+str(good),json.dumps({"type":"assistant","message":{"role":"assistant","content":msg}})+"\n")
            self.tool(script="hooks/stop_gate.py",ok=good,data=json.dumps({"transcript_path":str(transcript)}))

    def test_unseen_method(self):
        # 新说法只取到一部分时，作者能看到其余题名并单独补看。
        selected = self.tool("--task", "分镜", "--text", "空镜，只看雾里的公路。",
                             script="scripts/read.py")
        choices = selected.split("可补查　")[1].splitlines()[0].split("、")
        self.assertIn("声音", choices)
        self.assertNotIn("氛围", choices)
        self.assertNotIn("【声音】", selected)
        extra = self.tool("声音", script="scripts/read.py")
        self.assertIn("【声音】", extra)
        self.assertNotIn("【氛围】", extra)
        self.assertNotIn("可补查　", extra)

    def test_local_context(self):
        root = self.folder / "清单"
        root.mkdir()
        req = self.draft("清单/asks.txt",
                         "R1 | 12-18 | 第2镜撞门后踉跄，左臂被带偏 | 左臂 | 有效\n"
                         "R2 | 12-18 | 第1镜有旁白 | 旁白 | 有效\n"
                         "R3 | 12-18 | 第2镜加上爆炸 | 爆炸 | 撤回\n")
        parent = self.draft("清单/原稿.txt", "镜头1：旁白。\n镜头2：走进屋。")
        s = self.tool("start", "清单", "--text", "第二镜加强", "--parent", parent, "--shots", "2")
        self.assertIn("【受力】", s)
        self.assertIn("第1镜有旁白", s)
        self.assertNotIn("【声音】", s)
        self.assertNotIn("爆炸", s)
        s = self.tool("start", "整稿带清单", "--text", "按已定版写", "--asks", req)
        self.assertIn("【受力】", s)
        self.assertIn("【声音】", s)
        self.assertNotIn("爆炸", s)
        self.tool("start", "清单", "--text", "同名新稿", ok=False)
        self.assertIn("第二镜加强", self.tool("show", "清单", "--goals"))

    def test_merge_and_more(self):
        original = "\ufeff镜头1：她靠墙站住。\r\n镜头2：他走开。\n镜头3：她坐下。\r\n"
        parent = self.draft("混合换行.txt", original)
        patch = self.draft("替换行.txt", "镜头3：她摸索着坐下。")
        chosen = self.tool("start", "合稿", "--text", "改第三镜", "--parent", parent,
                           "--shots", "3", "--target", "可灵", "--goal", "体力不支")
        self.assertNotIn("靠墙站住", chosen)
        self.assertIn("--patch", chosen)
        extra = self.tool("show", "合稿", "--more", "1")
        self.assertIn("靠墙站住", extra)
        self.assertNotIn("他走开", extra)
        self.assertNotIn("## 改稿", extra)
        self.tool("finish", "合稿", "--patch", self.draft("越权.txt","镜头1：她走了。"), ok=False)
        self.tool("finish", "合稿", "--patch", patch)
        whole = (self.records/"稿件/合稿.txt").read_bytes()
        self.assertEqual(whole, original.replace("她坐下", "她摸索着坐下").encode())
        self.tool("verify", "合稿")
        new = self.tool("start", "换模型", "--from", "合稿", "--text", "保持原意", "--target", "其他模型")
        self.assertIn("体力不支", new)
        self.assertIn("从 可灵 换到 其他模型", new)
        self.assertNotIn("4.5 Preview", new)
        self.assertNotIn("Seedance", new)
        parent.write_text("已搬走", encoding="utf-8")
        self.tool("show", "合稿", ok=False)
        self.assertIn("体力不支", self.tool("show", "合稿", "--goals"))
        self.tool("verify", "合稿", ok=False)

    def test_page_and_goal(self):
        text = self.draft("长要求.txt", "不要加对白。\n"*140+"请体现压迫感。")
        args = ["start", "分页", "--file", text, "--goal", "空间不够", "--page-bytes", "1300"]
        first = self.tool(*args)
        self.assertIn("--page 2 --expect", first)
        stamp = first.split("--expect ")[1].split("〕")[0]
        finish = ["finish","分页","--prompt",self.draft("换说法.txt","两边的墙挤到肩头，背包取不下来。")]
        self.assertIn("末页",self.tool(*finish,ok=False))
        self.assertNotIn("--pages", first)
        self.assertFalse((self.records/"稿件/分页.txt").exists())
        self.tool(*args, "--page", "3", "--expect", stamp, ok=False)
        self.tool(*args, "--page", "2", ok=False)
        self.tool("start","分页","--page","2","--expect",stamp,"--page-bytes","1300","--goal","新条件",ok=False)
        self.tool(*args, "--page", "2", "--expect", "不一致", ok=False)
        different = self.tool("start","另一版",*args[2:])
        self.tool("start","另一版","--page-bytes","1300","--page","2","--expect",stamp,ok=False)
        pages = self.pages(first)
        self.assertIn("请体现压迫感", "".join(pages))
        self.assertEqual("".join(pages).count("不要加对白。"),140)
        self.assertGreaterEqual(len(pages),3)
        # 另一版、局部查询和目标查询不可替本轮取材。
        self.tool(*finish,"--pages",self.ticket(self.pages(different)[-1]),ok=False)
        self.assertNotIn("--pages",self.tool("show","分页","--goals"))
        handoff = self.pages(self.tool("show","分页","--page-bytes","1800"))
        self.assertEqual(self.ticket(handoff[-1]),self.ticket(pages[-1]))
        self.tool(*finish,"--pages",self.ticket(handoff[-1]))
        self.assertIn("空间不够", self.tool("verify","分页"))

    def ticket(self, output):
        return re.search(r"--pages ([0-9a-f]+)",output)[1]

    def pages(self,first):
        import shlex
        results = [first]
        while "〔尚有内容" in results[-1]:
            self.assertLess(len(results),32)
            line = results[-1].rsplit("〔尚有内容，续取 ",1)[1].strip().rstrip("〕")
            args=shlex.split(line)
            self.assertEqual(args[0],"scripts/video.py")
            results.append(self.tool(*args[1:]))
        self.assertIn("〔本段结束〕",results[-1])
        return results

    def test_actual_handoff(self):
        import shlex
        # 完全照回传的路径落稿，不能扰动版本，也不能用局部回执交整篇。
        parent = self.draft("交接原稿.txt", "镜头1：她靠墙站住。\n镜头2：他推门。")
        full = "镜头1：她靠墙站住。\n镜头2：他轻轻推门。"
        body = chr(96)*3+"text\n"+full+"\n"+chr(96)*3
        for name, opts in [("交行", ["--partial"]), ("交全文", [])]:
            start = self.tool("start", name, "--text", "改镜头2", "--parent", parent,
                              "--shots", "2", *opts, cwd=self.root)
            line = next(s for s in start.splitlines() if "scripts/video.py finish" in s)
            command = shlex.split(line[line.index("scripts/video.py finish"):])
            path = (self.root/command[-1]).resolve()
            self.assertEqual(path.parent, self.records/"任务"/name)
            with path.open("x", encoding="utf-8") as out:
                out.write("镜头2：他轻轻推门。")
            self.tool(*command[1:], cwd=self.root)
            self.tool("verify", name)
            self.assertIn("已有交付", self.tool("show", name))
            result = self.tool(script="hooks/codex_stop_adapter.py",
                               data=json.dumps({"last_assistant_message": body}))
            self.assertEqual(json.loads(result).get("decision")=="block", bool(opts))
        self.assertEqual((self.records/"稿件/交全文.txt").read_text(encoding="utf-8"), full)

    def test_no_assumption(self):
        self.tool("start","../改写","--text","新稿",ok=False)
        self.tool("start","无稿","--shots","4","--text","未给父稿",ok=False)
        self.tool("start","未核","--text","严格审","--brief",self.draft("需求.txt","严格检查"))
        self.assertIn("待作者",self.tool("finish","未核","--prompt",self.draft("未交.txt","船停在水上。"),ok=False))
        self.assertFalse((self.records/"稿件/未核.txt").exists())

    def test_conditional_methods(self):
        for line, yes, no in [
            ("下一镜他把包递给门外的男人。",["【剪接】","谁还拿着"],["【连招】"]),
            ("门外下雨，屋里静静的。",["【氛围】"],["谁还拿着"]),
            ("握姿不动，拇指要能按下播放键。",["够得到吗"],["【连招】"]),
            ("店里快打烊了，没有参考图。",[],["【连招】","【素材】"]),
            ("同名异物，两个人说的左边各有不同。",["实际指哪一件"],["【连招】"]),
            ("两个拳头，拳风方向不能不一样。学会之后还原散手。",["【连招】","【受力】","【特效】","同一招","尾迹"],["L168"]),
            ("换招要慢一点，让人看清改往哪。",["L168","【连招】","【变速】","未单测"],["【对白】"]),
            ("快打到脸时，从拳到爪，手指怎样张开。",["【连招】","中途改路"],["L168"]),
            ("扫腿临时换成踢击。",["【连招】","【受力】"],["【对白】"]),
            ("不要慢动作，只要出拳有力。",["【受力】"],["L168","【变速】"]),
            ("不要放慢出拳，别加残影、拖尾。",["【受力】"],["L168","【特效】"]),
            ("没有打斗，不是变招。快进慢出。",["【变速】"],["【连招】","L168"]),
            ("不加抢话。另一句要说清楚重音。",["L207"],["L205"]),
            ("不加台词、不加道具。光停在画面左边。",["【构图】"],["【对白】"]),
            ("别改原话、动作先后和机位。只交手腕被压下的一镜，不做机械变速。",["【受力】"],["【对白】","【变速】","【连招】"]),
            ("只交手机背面的字样。",["【展示】"],["【受力】","【连招】"]),
            ("这两人只交手一次。",["【连招】","【受力】"],["【对白】"]),
            ("音乐重音要配合鼓点。",["【声音】"],["L207","【对白】"]),
            ("音乐停住，台词重音落在最后一个字。",["【声音】","L207"],["L205"]),
            ("这句原话给谁听？",["【对白】","【反应】"],["【连招】"]),
            ("要有力量感，观众得看清变招。",["L168","中途改路"],["【对白】"]),
            ("旧去向还没打到，给出拳的大特写，迎镜。",["【构图】","近处放大"],["L168"]),
            ("主观时间里想明白，周围的声音离远。",["【变速】","【声音】"],["L168","【连招】"]),
            ("让水珠慢动作滑落。下一镜出拳。",["【变速】"],["L168"]),
            ("后景的人听到证词时忍住反应。",["【同框】","【反应】","要保密"],["L168","L205"]),
            ("两人抢话，但得听清。",["L205","【对白】","【反应】"],["L207"]),
            ("关键短句的重音没落对地方。",["L207","【对白】"],["L205"]),
            ("静物。只拍桌边暗下来的光。",["【氛围】"],["L168","L205","L207","【连招】"])]:
            result=read.selected([],line)
            for tag in yes:
                self.assertIn(tag,result,line)
            for tag in no:
                self.assertNotIn(tag,result,line)
        for phrase in ("变招","换招","慢动作","慢蓄快出","蓄力"):
            self.assertIn("L168 |",read.find_lesson(phrase))
        self.assertIn("特写→构图", self.tool("特写",script="scripts/read.py"))

    def test_actual_clues(self):
        # 不能只验标题。相同主题下，提示在句号、口语变体、不同目的和换镜后应有所区别。
        for line,yes,no in [
            ("他临触变招，给个特写，放慢一点让我看清。",["最先改道","L168"],[]),
            ("他临触变招。给个特写。放慢一点让我看清。",["最先改道","L168"],[]),
            ("把拳头快挨到脸才张开扣住手腕的过程拉长点，别一晃就过去。",["最先改道","L168"],[]),
            ("明明只打了一拳，怎么还有个白拳头朝另一个方向飞？",["哪个轮廓"],[]),
            ("一只手端碗，另一只手拿勺，还有两个人。",["【同框】"],["哪个轮廓","【受力】"]),
            ("他的最后两个字还没说完，她已经开口了。",["抢在哪个字","L205"],[]),
            ("不等她说完就开口了。",["L205"],[]),
            ("女主没有打断他，等他说完再开口。",["【对白】"],["L205"]),
            ("不要让她打断他，不要抢话，台词不要重音。",["【对白】"],["L205","L207"]),
            ("让她说“他也来了”时把“也”字往下压一点。",["L207"],["L205"]),
            ("画面里留着后景的掌柜。听到那个名字时他还在擦杯子。",["先发现谁知情"],["【受力】"]),
            ("水珠慢动作。下一镜出拳。",["【受力】"],["L168"]),
            ("打斗中说话。镜头7到10是同一段升格。",["【变速】"],["L168"]),
            ("他出拳。\n\n给树影一个慢动作。",["【变速】"],["L168"]),
            ("升格只给水滴。他出拳。",["【受力】"],["L168"]),
            ("手持镜头改成慢镜头，特写。",["【运动】"],["最先改道","【受力】","L168"]),
            ("压扁空罐，不要给火花和震屏。",["【受力】"],["【特效】"]),
            ("只有风声，没有人开口说话。",["【声音】"],["【对白】"]),
            ("剪掉对白，改拍两个人的手。",["【同框】"],["【对白】"]),
            ("他用同一招回敬。",["同一招靠什么"],["L168"]),
            ("让两个人的第一招前后呼应。",["同一招靠什么","【受力】"],[]),
            ("同样的招数换人使。",["同一招靠什么"],[]),
            ("他用原先那招回敬。",["同一招靠什么"],[]),
            ("门口的招牌和墙上的招牌前后呼应。",["【展示】"],["【连招】"]),
            ("这招手的动作和开头前后呼应。",[],["【连招】"]),
            ("前后是不同招式。",["【连招】"],["同一招靠什么"]),
            ("两招不同，只有声音前后呼应。",["【声音】"],["同一招靠什么"]),
            ("并非同一招，只是落点一样。",[],["同一招靠什么"]),
            ("第一招打出去。下一镜两处灯光前后呼应。",[],["同一招靠什么"]),
            ("铁棍半路改往腿上扫，特写给足。",["最先改道"],["L168"]),
            ("掌击途中改成扣腕。给个特写，看清哪根手指先收。",["最先改道"],["L168"]),
            ("航拍途中改成逆光。先看清轮廓。",["【氛围】"],["最先改道","【连招】"]),
            ("脚步声，只有低声呼吸，删掉心声。",["【声音】"],["【对白】"]),
            ("一只手掌心托住下巴，照原来的节奏蹭。",[],["同一招","【受力】"]),
            ("只是留后景。第 5 镜听到那个名字。",["【同框】"],["先发现谁知情"])]:
            s=read.selected([],line)
            for key in yes:
                self.assertIn(key,s,line)
            for key in no:
                self.assertNotIn(key,s,line)

    def test_direct_and_seen(self):
        out=self.tool("抢话","变招","后景反应",script="scripts/read.py")
        for key in ("L205","要保密","最先改道"):
            self.assertIn(key,out)
        self.assertNotIn("L168",out)
        first=self.tool("--task","分镜","--text","她回答他，两人对话。",script="scripts/read.py")
        token=re.search(r"--seen ([0-9a-f.]+)",first)[1]
        s=self.tool("start","重音复用","--text","台词换一种说法","--topic","重音","--seen",token,"--explain")
        self.assertNotIn(read.methods()["对白"].body,s)
        self.assertIn("L207",s)
        self.assertNotIn("L205",s)
        self.assertIn("抢话",s)
        p=json.loads((self.records/"任务/重音复用/要求.json").read_text(encoding="utf8"))["plan"]
        self.assertEqual(p["offered"]["对白"],["重音"])
        more=self.tool("show","重音复用")
        self.assertIn(read.methods()["对白"].body,more)
        self.assertIn("L207",more)
        # 两处原件只有各自的一半，不能合成一个动作。
        doc=self.draft("云影.txt","给树影一个慢动作。")
        other=self.tool("start","不同依据","--text","他出拳。","--file",doc)
        self.assertNotIn("L168",other)

    def test_sheet_details(self):
        f=self.draft("原音清单.txt","R1 | 当次 | 第2镜原声 | 啊—— | 有效\n"
                     "R2 | 当次 | 第2镜平静 | 口型 | 有效\nR3 | 当次 | 第2镜添重音 | 重音 | 撤回\n")
        p=self.draft("原音底稿.txt","镜头1：大门合上。\n镜头2：他回来了。")
        for label,opts in [("原音",[]),("原音局部",["--parent",p,"--shots","2"])]:
            s=self.tool("start",label,"--text","照这个写","--asks",f,*opts)
            for needle in ("【对白】","啊——","口型","有效要求 2 条"):
                self.assertIn(needle,s)
            self.assertNotIn("L207",s)
            self.assertNotIn("R3 ",s)
        other=self.tool("start","别镜","--text","只调第一镜","--asks",f,"--parent",p,"--shots","1")
        self.assertNotIn("【对白】",other)
        no=self.draft("不要说.txt","R1 | 当次 | 不加台词，只留低声呼吸 | 心声；残影 | 有效\n"
                       "R2 | 当次 | 两个方案选一 | 抢话|沉默 | 有效")
        msg=self.tool("start","删声","--asks",no,"--text","按清单写")
        self.assertIn("【声音】",msg)
        self.assertIn("哪个轮廓",msg)
        self.assertNotIn("【对白】",msg)

    def test_prior_mapping(self):
        s=self.draft("核原位置.txt","镜头1：窗下。\n镜头2：灯前。")
        req=self.draft("核位置清单.txt","R1 | 当前 | 他说“我不去”时把最后一个字放轻 | 窗下 | 有效")
        self.tool("start","位置甲","--text","两镜","--goal","2:R1","--asks",req)
        self.tool("finish","位置甲","--prompt",s)
        msg=self.tool("start","位置乙","--from","位置甲","--text","调亮","--shots","2")
        self.assertIn("L207",msg)
        msg=self.tool("start","位置丙","--from","位置甲","--text","调亮","--shots","1")
        self.assertNotIn("L207",msg)
        self.tool("start","重排位置","--from","位置甲","--text","重新排")
        self.tool("finish","重排位置","--prompt",s)
        other=self.tool("start","位置未定","--from","重排位置","--text","调亮","--shots","2")
        self.assertIn("旧镜号",other)
        self.assertNotIn("L207",other)
        msg=self.tool("finish","位置未定","--prompt",s,"--at","2:R1",ok=False)
        self.assertIn("L207",msg)

    def test_revisit_without_word_lock(self):
        # 给指定位置和相反意思做提示。镜一有词不能代替镜二，作者仍可换词换手段。
        self.tool("start","原意核","--text","这场要有抢话","--goal","1,2:抢话")
        d=self.draft("原意核.txt","镜头1：她抢话。\n镜头2：他等她说完才开口。")
        r=json.loads(self.tool("finish","原意核","--prompt",d,"--json"))
        self.assertTrue(r["ready"])
        self.assertEqual(r["revisit"],["镜2 抢话"])
        self.assertIn("不要求补词",self.tool("verify","原意核"))
        self.tool("start","接着说","--text","她抢话")
        alt=self.draft("另一说法.txt","镜头1：他话音未落，她已开口。")
        r=json.loads(self.tool("finish","接着说","--prompt",alt,"--json"))
        self.assertEqual(r["revisit"],[])
        self.assertEqual((self.records/"稿件/接着说.txt").read_bytes(),alt.read_bytes())

    def test_transfer_across_subjects(self):
        for line,yes,no in [
            ("广播原话按录音单。后景的人给花浇水。观众看出她认出来了。两人都在画内，机位锁死。",["【声音】","【对白】","要保密"],["L205"]),
            ("跳板反弹让他起跳。慢一下，无对白。",["【受力】","【变速】"],["L168","【对白】"]),
            ("起重钩看起来大得吓人，最后看清碰没碰到船。",["【规模】","【受力】"],["【连招】"]),
            ("空镜。只写以下镜头，每个镜头以这里给的字样开头。",["【氛围】"],["【展示】","【对白】"]),
            ("包装上的字样要能正读。",["【展示】"],["【对白】"])]:
            with self.subTest(line=line):
                s=read.selected([],line)
                for key in yes:self.assertIn(key,s)
                for key in no:self.assertNotIn(key,s)

    def test_design_inputs(self):
        f=self.draft("分镜依据.txt","按原意只改结尾，门边的人在窗上留下一个手印。")
        extra=self.draft("分镜批注.txt","不能先把手印擦掉。")
        sheet=self.draft("分镜要求.txt","R1 | 当前 | 原声 | 啊—— | 有效\nR2 | 旧稿 | 增加火花 | 火花 | 撤回（本轮取消）\n")
        stop=self.draft("避用.txt","爆炸")
        asset=self.draft("取材文件.dat","离线模拟素材")
        args=["--task","分镜","--file",f,"--note",extra,"--asks",sheet,"--avoid",stop,"--asset",asset,
              "--topic","后景的人听懂了但不露","--explain"]
        s=self.tool(*args,script="scripts/read.py")
        for term in ("要保密","原声","啊——","爆炸","【素材】","【对白】","分镜依据.txt",
                     f.read_text(encoding="utf8"),extra.read_text(encoding="utf8")):
            self.assertIn(term,s)
        for term in ("【特效】","R2 ","火花"):
            self.assertNotIn(term,s)
        self.assertNotIn("finish",s)
        token=re.search(r"--seen ([0-9a-f.]+)",s)[1]
        submit=self.tool("start","设计接稿","--file",f,"--note",extra,"--asks",sheet,
                         "--topic","后景的人听懂了但不露","--seen",token,"--text","他不等她说完就开口。")
        self.assertIn("L205",submit)
        self.assertIn("啊——",submit)
        self.assertNotIn("要保密",submit)
        handoff=self.tool("show","设计接稿")
        self.assertIn("要保密",handoff)
        self.assertIn("后景的人听懂了但不露",handoff)
        self.assertNotIn("取材补述",self.tool("show","设计接稿","--goals"))
        self.assertIn("后景反应",self.tool("--list",script="scripts/read.py"))
        self.assertIn("未找到主题",self.tool("不存在的方法",script="scripts/read.py",ok=False))

    def test_portable_update(self):
        # 独立工作副本里给已有方法增补一条。重复、失效来源与过时标记不能静默带入。
        old=self.tool("--task","分镜","--text","视线。",script="scripts/read.py")
        token=re.search(r"--seen ([0-9a-f.]+)",old)[1]
        care="scripts/care.py"
        home=Path(json.loads(self.tool("begin","--id","课堂",script=care))["edit"])
        p=home/health.NAMES[0]/"references/focus.md"
        original=p.read_text(encoding="utf8")
        tip="> 补充 隔帘对看 纱帘 + 视线 看向 | 离线演练。挡住了眼睛时，凭什么认出他在等谁？\n"
        def insert(line):
            p.write_text(original.replace("## 视线\n","## 视线\n"+line),encoding="utf8")
        for phrase in ("抢话","视线","站位"):
            insert(tip.replace("隔帘对看",phrase))
            self.assertIn("短名",self.tool("check","--id","课堂",script=care,ok=False))
        insert(tip.replace("离线演练","离线演练 L999999"))
        self.assertIn("L999999",self.tool("check","--id","课堂",script=care,ok=False))
        insert(tip)
        v=json.loads(self.tool("check","--id","课堂",script=care))
        self.assertEqual(list(v["affected"]),["视线"])
        search=home/health.NAMES[0]/"scripts/read.py"
        self.assertIn("离线演练",self.tool("隔帘对看",script=search))
        new=self.tool("--task","分镜","--text","纱帘还垂着。她看向门边。","--seen",token,script=search)
        self.assertIn("离线演练",new)
        self.assertNotIn("离线演练",self.tool("--text","纱帘垂下。下一镜看向门边。",script=search))
        insert("")
        self.assertEqual(json.loads(self.tool("check","--id","课堂",script=care))["files"],[])

    def test_seen(self):
        s = self.tool("--task","分镜","--text","两人对话，近处先说。",script="scripts/read.py")
        token = re.search(r"--seen ([0-9a-f.]+)",s)[1]
        args = ["start","承接","--text","两人对话，抢话，后景听到时才反应。","--quote","我去。"]
        out = self.tool(*args,"--seen",token)
        original = read.methods()["对白"].body
        self.assertNotIn(original,out)
        self.assertIn("本轮已读",out)
        self.assertIn("L205",out)
        self.assertIn("要保密",out)
        self.assertIn("我去。",out)
        self.assertIn(original,self.tool("show","承接"))
        self.assertIn(original,self.tool(*args,"--seen","f.000000000000"))
        self.assertIn("原话缺失",self.tool("finish","承接","--prompt",self.draft("话变了.txt","你去。"),ok=False))

    def test_material_scope(self):
        (self.folder/"底稿").mkdir()
        parent=self.draft("底稿/全文.txt","总述，雨雾与倒塌的巨楼。\n镜头1：接住递来的纸。\n镜头2：她说{知道了}。\n镜头3：尾灯故障。")
        self.draft("底稿/asks.txt","R1 | 1 | 开场给尺度参照 | 巨楼 | 有效\nR2 | 2 | 第2镜要听到她回答 | 知道了 | 有效")
        s=self.tool("start","点名","--parent",parent,"--text","改第2镜和总述的重音")
        self.assertIn("【对白】",s)
        self.assertIn("L207",s)
        self.assertNotIn("【规模】",s)
        self.assertNotIn("【氛围】",s)
        self.assertIn(parent.read_text(encoding="utf8"),s)
        self.assertIn("有效要求 2 条",s)
        self.assertIn("开场给尺度参照",s)
        self.assertIn("尾灯故障",self.tool("show","点名","--more","3"))
        unknown=self.tool("start","原意","--parent",parent,"--text","照旧重写")
        for item in ("【规模】","【对白】","【氛围】"):
            self.assertIn(item,unknown)
        probe=self.tool("start","指定范围","--parent",parent,"--text","改整稿","--also","2")
        self.assertIn("【对白】",probe)
        self.assertNotIn("【规模】",probe)
        self.tool("start","错号","--parent",parent,"--text","改整稿","--also","4",ok=False)
        self.assertIn("## 审核",self.tool("start","审核","--parent",parent,"--text","SENSITIVE_RESULT，改台词"))
        self.assertNotIn("【对白】",self.tool("start","删减要求","--parent",parent,"--text","不要慢动作。"))
        self.assertNotIn("【对白】",self.tool("start","改一词","--parent",parent,"--task","替字",
                                           "--text","一字","--replace","巨楼","高楼"))

    def test_same_parent(self):
        txt = self.draft("旧全文.txt","镜头1：在门槛外停住。\n镜头2：他把沾水的信递过去。")
        asks = self.draft("交信清单.txt","R1 | 本轮 | 门外不进屋 | 门槛外 | 有效")
        for name in ("交信甲","交信另稿"):
            self.tool("start",name,"--text","写两镜","--asks",asks,"--lock","门槛外",
                      "--goal","递信时拳风只是拖尾，不是第二次出拳")
            self.tool("finish",name,"--prompt",txt)
        args=["--from","交信甲","--text","递信时挥拳，给个特写"]
        head=self.tool("start","交信乙",*args)
        self.assertIn("【特效】",head)
        stamp=re.search(r"--seen ([0-9a-f.]+-p[0-9a-f]+)",head)[1]
        short=self.tool("start","交信丙",*args,"--also","2","--seen",stamp)
        self.assertIn("同一底稿",short)
        self.assertIn("他把沾水的信",short)
        self.assertNotIn("在门槛外停住",short)
        self.assertIn("门外不进屋",short)
        self.assertIn("逐字 门槛外",short)
        bad=self.draft("误改全文.txt","镜头1：进屋。\n镜头2：他把沾水的信递过去。")
        self.assertIn("逐字锁",self.tool("finish","交信丙","--prompt",bad,ok=False))
        # 取错标记、换采用版本（即使同字）、局改、换会话和未关联外部底稿均不能跳过原稿。
        for label,opts in [
                ("交信丁",["--from","交信另稿","--seen",stamp]),
                ("交信戊",["--from","交信甲","--seen",stamp[:-1]+("0" if stamp[-1]!="0" else "1")]),
                ("交信己",["--from","交信甲","--seen",stamp,"--shots","1"]),
                ("交信庚",["--from","交信甲"]),
                ("交信辛",["--parent",txt,"--seen",stamp])]:
            s=self.tool("start",label,"--text","改一次构图",*opts)
            self.assertIn("在门槛外停住",s)
        self.assertIn("在门槛外停住",self.tool("show","交信丙"))
        independent=self.tool("start","独立谈话","--from","交信甲","--text","只改抢话")
        self.assertNotIn("【特效】",independent)

    def test_goal_scope(self):
        (self.folder/"对照").mkdir()
        parent=self.draft("对照/基准.txt","镜头1：越肩拍掌心。\n镜头2：越肩拍掌心。\n镜头3：手松开。")
        self.draft("对照/asks.txt","R3 | 1 | 不要挡住手 | 越肩|肩后；掌心 | 有效\nR4 | 1 | 第2镜手松开 | 松开 | 有效")
        alt=self.draft("换角度.txt","镜头1：越肩拍掌心。\n镜头2：从桌下仰拍五指一根根张开。\n镜头3：手松开。")
        self.tool("start","举手","--parent",parent,"--text","换拍法","--goal","1,2:让人看清手中没东西")
        raw=json.loads(self.tool("finish","举手","--prompt",alt,"--json"))
        self.assertTrue(raw["ready"])
        self.assertIn("R3 越肩|肩后 原1-2→现1"," ".join(raw["warnings"]))
        self.assertEqual([x["range"] for x in raw["goal_targets"]],["1","2"])
        self.assertEqual(raw["asks_checked"][1]["scopes"][0]["only_elsewhere"],[["松开"]])
        self.tool("start","两处","--parent",parent,"--text","两处都要能看清","--goal","1,2:R3")
        r=json.loads(self.tool("finish","两处","--prompt",alt,"--json"))
        rec=r["asks_checked"][0]
        self.assertTrue(r["ready"])
        self.assertEqual(rec["missing"],[])
        self.assertEqual(rec["scopes"][0]["only_elsewhere"],[])
        self.assertEqual(rec["scopes"][1]["only_elsewhere"],[["越肩","肩后"],["掌心"]])
        self.assertIn("镜 2 以外才找到",self.tool("verify","两处"))
        self.assertIn("不要挡住手",self.tool("show","两处","--goals"))
        moved=self.tool("start","重排","--from","两处","--text","重新排顺序")
        self.assertIn("旧镜号",moved)
        self.tool("finish","重排","--prompt",alt,"--at","R3",ok=False)
        r=json.loads(self.tool("finish","重排","--prompt",alt,"--at","1-2:R3","--json"))
        self.assertEqual(len(r["asks_checked"][0]["scopes"]),1)
        self.assertEqual(r["asks_checked"][0]["scopes"][0]["only_elsewhere"],[])
        self.assertIn("1-2:R3",self.tool("show","重排","--goals"))
        self.assertIn("旧镜号",self.tool("start","又一稿","--from","重排","--text","小改","--shots","1"))
        self.tool("start","未标","--parent",parent,"--text","改构图")
        r=self.tool("finish","未标","--prompt",alt,"--at","4:R3")
        self.assertIn("未定位",r)
        self.assertIn("不要挡住手",self.tool("show","未标","--goals"))

    def test_locations(self):
        for raw in ("第7镜和第17镜","第7、17镜","镜头7，镜头17","7,17:看清哪儿动了"):
            self.assertEqual(shot_targets.scoped(raw)[0],[[7],[17]])
        self.assertEqual(shot_targets.scoped("第7至9镜转身")[0],[[7,8,9]])
        for s in ("镜头2.5秒","镜头12秒","7:30日出","v2 曾提到第7镜，已重排","两个镜头"):
            self.assertEqual(shot_targets.scoped(s)[0],[])

    def test_ratio_time_and_sound(self):
        import signals
        for spec in ("16:9横屏、720P","16 ： 9 电影","9:16","4:3竖屏","1:1","2:1，横幅",
                     "7: 30日出","00:05:12 转身","0:5秒，开始"):
            self.assertEqual(shot_targets.scoped(spec),([],spec))
        for spec,num in (("第16镜停住",16),("16:动作",16),("1:3人一起走",1),("4:3人共舞",4)):
            self.assertEqual(shot_targets.scoped(spec)[0],[[num]])
        for word in ("回声清亮起来","嗓门响亮起来"):
            self.assertNotIn("亮起",signals.clean(word))
        self.assertIn("亮起",signals.clean("音乐清亮起来，门灯亮起。"))

    def test_quoted_emphasis(self):
        import continuity
        for opening,closing,tag in (("“","”","字"),("「","」","这个字"),("『","』","这两个字")):
            def lead(who):
                text=f"镜头3：有人问「还能走吗」{who}把{opening}能{closing}{tag}拖长一点说：{{能走。}}"
                return next(continuity.heard(text,["能走。"]))
            self.assertIn("师傅",lead("师傅")[1])
            self.assertIn(opening+"能"+closing,lead("师傅")[1])
            self.assertNotIn("\0",lead("师傅")[1])
            self.assertNotIn("有人",lead("师傅")[1])
            self.assertNotEqual(lead("师傅"),lead("学徒"))
        text="镜头4：她说「大门」他回「早关了。」"
        self.assertEqual(list(continuity.heard(text,["大门","早关了。"])),[(4,"她说"),(4,"他回")])
        line="镜头5：字幕：“等等。”她说「<换气>等等。」他回「好。」"
        self.assertEqual(list(continuity.heard(line,["等等。","好。"],"HappyWan")),[(5,"她说"),(5,"他回")])

    def test_timed_heads(self):
        src="镜头1（0-4秒）从门外看。\r\n镜头2 (4s–6s) 屋内。\n镜头3【6至7.5秒】转身。"
        a,shots,heads=scene.lines(src.encode())
        self.assertEqual(shots,{1:0,2:1,3:2})
        self.assertEqual(heads[1],"镜头1（0-4秒）")
        self.assertEqual(scene.HEAD.fullmatch("镜头1（0-4秒）：入场")["head"],"镜头1（0-4秒）：")
        for s in ("镜头1（近景）没有分隔符","镜头1（0-4）无单位","镜头1（0-4秒)括号不配",
                  "镜头1（0-4秒）","镜头1（0-4秒）\n下一行","镜头1 入场"):
            with self.assertRaises(ValueError):
                scene.lines(s.encode())
        source=self.draft("带窗镜.txt",src)
        view=scene.take(source,"2")
        self.assertEqual(view.merge("镜头2 (4s–6s) 走近。",view.key),src.replace("屋内","走近").encode())
        for patch in ("镜头2 (4s–7s) 走近。","镜头2 (4s–6s)：走近。","镜头1（0-4秒）走近。"):
            with self.assertRaises(ValueError):
                view.merge(patch,view.key)

    def test_draft_changes(self):
        # 整稿后才出现的关系要能从真实候选回查，不能只核取材时说过什么。
        s=self.tool("start","成稿","--text","她回答，他接话。")
        self.assertIn("【对白】",s)
        self.assertNotIn("L205",s)
        self.assertNotIn("L207",s)
        draft=self.draft("成稿初稿.txt","镜头1：他说到最后一个字才放轻。\n镜头2：她没说完，他就开口了。")
        command=["finish","成稿","--prompt",draft]
        msg=self.tool(*command,ok=False)
        self.assertIn("镜1 · 重音",msg)
        self.assertIn("镜2 · 抢话",msg)
        self.assertIn("L207",msg)
        self.assertIn("L205",msg)
        token=re.search("--checked ([0-9a-f]+)",msg)[1]
        self.assertFalse((self.records/"稿件/成稿.txt").exists())
        self.assertFalse((self.records/"检查/交稿-成稿.json").exists())
        self.tool("start","成稿另版","--text","她回答，他接话。")
        self.tool("finish","成稿另版","--prompt",draft,"--checked",token,ok=False)
        draft.write_text(draft.read_text(encoding="utf8")+"他放下帽子。",encoding="utf8")
        out=json.loads(self.tool(*command,"--checked",token,"--json",ok=False))
        self.assertFalse(out["ready"])
        self.assertNotEqual(out["resume"],"--checked "+token)
        args=out["resume"].split()
        self.tool(*command,*args,"--at","2:核对先后",ok=False)
        result=json.loads(self.tool(*command,*args,"--json"))
        self.assertTrue(result["ready"])
        self.assertEqual(result["focus_confirmed"],args[1])
        self.assertEqual(draft.read_bytes(),(self.records/"稿件/成稿.txt").read_bytes())
        self.tool("verify","成稿")

    def test_contact_does_not_add_voice(self):
        self.tool("start","掌心接触","--text","室内景。")
        f=self.draft("手掌.txt","镜头1：他用掌心压住伤口闷哼一声。")
        out=json.loads(self.tool("finish","掌心接触","--prompt",f,"--json"))
        self.assertTrue(out["ready"])
        self.assertFalse(any(n["check"] for n in out["draft_focus"]))
        self.assertEqual((self.records/"稿件"/"掌心接触.txt").read_bytes(),f.read_bytes())
        self.tool("verify","掌心接触")

    def test_unread_force_returns_as_reminder(self):
        before="她压住怒火，把杯子放回桌上。"
        for i,(draft,expected) in enumerate([
                ("她压住怒火，反手把杯子砸在桌角。",True),
                ("她压住怒火，把杯子轻轻放回去。",False),
                ("她压住箱盖。",True)]):
            name="补受力"+str(i)
            self.tool("start",name,"--text",before)
            f=self.draft(name+".txt","镜头1："+draft)
            out=json.loads(self.tool("finish",name,"--prompt",f,"--json"))
            self.assertNotIn("受力",out["offered"])
            self.assertTrue(out["ready"])
            self.assertEqual([x["shots"] for x in out["draft_focus"] if x["name"]=="受力" and not x["check"]],
                             [[1]] if expected else [])

    def test_reading_does_not_confirm_drafts(self):
        for i,(brief,line,topic) in enumerate([
                ("她压住哭腔。","只听画外音。","声音"),
                ("配乐别把后半句给压住。","她说“停。”","对白"),
                ("空房。","妖怪被金光压住，膝盖碰到石阶。","受力")]):
            name="查词"+str(i)
            shown=self.tool("start",name,"--text",brief)
            plan=json.loads((self.records/"任务"/name/"要求.json").read_text(encoding="utf8"))["plan"]
            if i<2:
                self.assertIn(read.methods()[topic].body,shown)
                self.assertIn(topic,plan["offered"])
                self.assertNotIn(topic,plan["check_basis"])
            f=self.draft(name+".txt","镜头1："+line)
            result=json.loads(self.tool("finish",name,"--prompt",f,"--json",ok=False))
            self.assertIn(topic,[x["name"] for x in result["draft_focus"] if x["check"]])

    def test_newly_drawn(self):
        for index,(line,item) in enumerate([
            ("他挥拳打中门板。","受力"),("手掌射出一道光束。","特效"),
            ("只听画外音。","声音"),("他转身说“别等了”。","对白"),("他应道{嗯}。","对白")]):
            label="新增"+str(index)
            self.tool("start",label,"--text","空房的压迫感。")
            f=self.draft(label+".txt","镜头1："+line)
            data=json.loads(self.tool("finish",label,"--prompt",f,"--json",ok=False))
            self.assertTrue(any(n["name"]==item and n["shots"]==[1] and n["check"] for n in data["draft_focus"]))
            self.assertFalse((self.records/"稿件"/(label+".txt")).exists())
        self.tool("start","小调整","--text","室内景。")
        f=self.draft("小调整.txt","灯亮起。机位从门边推近。")
        out=json.loads(self.tool("finish","小调整","--prompt",f,"--json"))
        self.assertTrue(out["ready"])
        self.assertIn("运动",[x["name"] for x in out["draft_focus"]])
        p=self.draft("局改底本.txt","镜头1：他一拳击中门板。\n镜头2：雨落在台阶上。")
        self.tool("start","局改新增","--text","改天气。","--parent",p,"--shots","2")
        patch=self.draft("门板补丁.txt","镜头2：他又一拳击中门板。")
        msg=self.tool("finish","局改新增","--patch",patch,ok=False)
        self.assertIn("镜2 · 受力",msg)
        self.assertNotIn("镜1 ·",msg)
        token=re.search("--checked ([0-9a-f]+)",msg)[1]
        illegal=self.draft("另一镜.txt","镜头1：他一拳击中门板。")
        self.assertIn("越权",self.tool("finish","局改新增","--patch",illegal,"--checked",token,ok=False))
        fine=self.draft("台阶.txt","镜头2：雪落在台阶上。")
        result=json.loads(self.tool("finish","局改新增","--patch",fine,"--json"))
        self.assertTrue(result["ready"])
        self.assertFalse(any(x["name"]=="受力" for x in result["draft_focus"]))

    def test_confirm_not_review(self):
        f=self.draft("核审稿.txt","门外的人低声说{是我}。")
        brief=self.draft("核审需求.txt","留声。")
        self.tool("start","核审","--text","门外有人。","--brief",brief)
        args=["finish","核审","--prompt",f,"--json"]
        out=json.loads(self.tool(*args,ok=False))
        self.assertEqual(out["kind"],"precheck")
        args+=out["resume"].split()
        self.assertFalse(json.loads(self.tool(*args,ok=False))["ready"])
        self.assertFalse((self.records/"稿件/核审.txt").exists())
        def fixture(who):
            return self.draft("离线"+who+".json",json.dumps(dict(binding=out["binding"],reviewer=who,
                   evidence="仅模拟字段核对，不代表实际评审",warnings=[],unresolved=[])))
        a,b=fixture("甲"),fixture("乙")
        self.tool(*args,"--review",a,"--independent",a,ok=False)
        self.assertTrue(json.loads(self.tool(*args,"--review",a,"--independent",b))["ready"])

    def test_final_page_only(self):
        prior=self.tool("--text","两人对话。",script="scripts/read.py")
        token=re.search(r"--seen ([0-9a-f.]+)",prior)[1]
        text=self.draft("多页原话.txt","只看下雨的空镜。\n"*111+"再听两人对话，有人抢话。")
        params=["start","末页","--file",text,"--explain","--seen",token,"--page-bytes","650"]
        out=self.pages(self.tool(*params))
        self.assertGreater(len(out),3)
        for page in out[:-1]:
            self.assertNotIn("才用 --seen",page)
            self.assertNotIn("--pages ",page)
            self.assertNotIn("scripts/video.py finish",page)
        self.assertIn("才用 --seen",out[-1])
        self.assertIn("L205","".join(out))
        self.assertIn("--pages ",out[-1])
        other=self.tool("show","末页")
        self.assertIn("【对白】",other)
        self.assertIn("--pages ",other)
        args=["finish","末页","--prompt",self.draft("末页候选.txt","只见雨雾。"),"--json"]
        msg=json.loads(self.tool(*args,ok=False))
        self.assertIn("末页",msg["errors"][0])
        self.tool(*args,"--pages",self.ticket(other))

    def test_page_reassembly(self):
        sample=("镜头1：推门。\n镜头2："+ "大雨🎬"*2300 +"\n\n镜头3：关门。\nR8 一句原话")
        for n in (13,500,scene.PAGE_BYTES):
            chunks=scene.chunk(sample,n)
            self.assertEqual("".join(chunks),sample)
            self.assertTrue(all(len(b.encode())<=n for b in chunks))
        args=read.parser().parse_args([])
        first=read.paginate(sample,args)
        self.assertIn("镜 1（1）",first)
        args.page,args.expect=2,re.search(r"--expect ([^〕]+)",first)[1]
        second=read.paginate(sample,args)
        self.assertIn("本行下页继续",second)
        args.page=3
        with self.assertRaises(ValueError):
            read.paginate(sample,args)
        args.expect=re.search(r"--expect ([^〕]+)",second)[1]
        self.assertIn("接上页同一行",read.paginate(sample,args))
        args.page_bytes=6000
        with self.assertRaises(ValueError):
            read.paginate(sample,args)


    def test_revision_methods(self):
        text=("全景，巨大的倒塌高楼和雨雾。\n镜头1：低声说{回来}。\n"
              "镜头2：变招，重拳击中肩膀。\n镜头3：特效光束扫过墙面。")
        parent=self.draft("多种戏.txt",text)
        for i,request in enumerate(("全稿重新设计一版，越打越狼狈。","整段重写，重点改第2镜的力量感。",
                                    "保留之前的东西，再做一版，攻防设计加强。","重写全段，不要慢动作。",
                                    "整段压迫感再重些，第2镜那一下我喜欢。","重写一版，保留第2镜。",
                                    "整段重写，台词一个字不动，只改表演和张力。","重写一版，越打越狼狈，其他照旧。")):
            s="".join(self.pages(self.tool("start","多种戏"+str(i),"--parent",parent,
                                          "--text",request,"--topic","连招")))
            for title in ("对白","反应","特效","受力","连招","氛围","剪接"):
                self.assertIn("【"+title+"】",s)
        limits=self.tool("start","不重写","--parent",parent,"--text","不要重写整段，只改抢话")
        self.assertNotIn("【特效】",limits)
        s=self.tool("start","多种戏局改","--parent",parent,"--text","只改第2镜，交整稿。","--shots","2")
        self.assertIn("【受力】",s)
        self.assertNotIn("【对白】",s)
        self.assertNotIn("【特效】",s)

    def test_remote_reference(self):
        first="镜头1：玻璃缝里一道细长白光，压住门边的影子。"
        tail="镜头7：同一道细长白光，压住门边的影子。这回后景有人低声说{等一下}。"
        text="\n".join([first,*[f"镜头{n}：手指敲桌。" for n in range(2,7)],tail])
        parent=self.draft("光影呼应.txt",text)
        s=self.tool("start","光影局改","--parent",parent,"--text","动开头的光线，给全稿。","--shots","1")
        self.assertIn(tail,s)
        self.assertIn("【对白】",s)
        self.assertNotIn("镜头5：",s)
        self.assertIn("越权",self.tool("finish","光影局改","--patch",
                                     self.draft("越权改尾.txt",first+"\n"+tail),ok=False))
        self.assertIn(first,self.tool("start","光影倒查","--parent",parent,"--text","改尾声","--shots","7"))
        for title,params in (("提到",["--text","顾着第6镜的接法"]),
                             ("确认",["--text","照原意改","--goal","2,6:那声敲击要对上"])):
            s=self.tool("start","光影"+title,"--parent",parent,"--shots","2",*params)
            self.assertIn("镜头6：",s)
            self.assertNotIn(tail,s)

    def test_revision_delta(self):
        old="镜头1：她说{我知道了}。中间留半口气，最后三个字压低。"
        b="镜头2：灯灭。"
        parent=self.draft("原对白.txt",old+"\n"+b)
        new=old.replace("中间留半口气","一口气说到底")
        for title,option,flag in (("全交","--patch",[]),("局交","--prompt",["--partial"])):
            self.tool("start",title,"--parent",parent,"--text","换读法，保留原句","--shots","1",
                      "--goal","1:让接话前的迟疑听得出来","--quote","我知道了",*flag)
            out=self.tool("finish",title,option,self.draft("改读法"+title+".txt",new))
            self.assertIn("中间留半口气",out)
            self.assertIn("一口气说到底",out)
            raw=json.loads(self.tool("verify",title,"--json"))
            self.assertTrue(raw["ready"])
            self.assertIn("changes",raw)
            details=self.tool("show",title,"--changes")
            for item in (old,new):
                self.assertIn(item,details)
            self.assertNotIn(b,details)
            follow=self.tool("start","接"+title,"--from",title,"--shots","2","--text","灯亮晚一点")
            self.assertIn(new,follow)
            self.assertIn("迟疑听得出来",follow)
            self.assertIn(b,follow)

    def test_common_material_reuse(self):
        header="总述　旧车站的雨夜。"
        distant="旧车站值班室的门开着"
        near="只第2镜能听到汽笛"
        parent=self.draft("车站正文.txt",header+"\n镜头1：开门。\n镜头2：汽笛。\n镜头3：灯亮。")
        asks=self.draft("车站要求.txt",f"R1 | 1 | {distant} | 旧车站 | 有效\nR2 | 2 | {near} | 汽笛 | 有效")
        for i in ("车站甲","车站另"):
            self.tool("start",i,"--text","回车站","--asks",asks,"--goal","独自等车","--lock","旧车站")
            self.tool("finish",i,"--prompt",parent)
        s=self.tool("start","车站全","--from","车站甲","--text","全稿重写，雨雾更浓")
        token=re.search(r"--seen (\S+)",s)[1]
        def local(title,which,stamp,*options):
            return "".join(self.pages(self.tool("start",title,"--from",which,"--shots","2",
                 "--text","汽笛轻点","--seen",stamp,*options)))
        short=local("车站乙","车站甲",token,"--page-bytes","550")
        self.assertNotIn(header,short)
        self.assertNotIn(distant,short)
        for literal in (near,"镜头2：汽笛","独自等车","逐字 旧车站"):
            self.assertIn(literal,short)
        stamp=re.search(r"才用 --seen (\S+)",short)[1]
        self.assertNotIn(distant,local("车站丙","车站甲",stamp))
        for full in (local("车站换稿","车站另",token),local("车站换平台","车站甲",stamp,"--target","可灵"),
                     local("车站失效","车站甲",token[:-1]+("f" if token[-1]!="f" else "0")),
                     "".join(self.pages(self.tool("show","车站乙")))):
            self.assertIn(header,full)
            self.assertIn(distant,full)
        self.tool("finish","车站乙","--pages",self.ticket(short),
                  "--patch",self.draft("车站轻.txt","镜头2：轻轻一声汽笛。"))
        done=json.loads(self.tool("verify","车站乙","--json"))
        self.assertEqual(len(done["asks_checked"]),2)
        self.assertIn(distant,local("另版车站","车站乙",stamp))


    def test_repeated_action_goal(self):
        # 未标镜号时只有拍法相似，明确目标指出回敬时才有依据补同招方法。
        text="镜头1：手腕翻过护栏，袖边蹭过栏杆的白漆。\n" \
             "镜头2：座钟。\n镜头3：桌角。\n镜头4：门口。\n镜头5：同一个位置，袖边蹭过栏杆的白漆。"
        src=self.draft("过栏原稿.txt",text)
        self.tool("start","过栏甲","--text","前后两次出手","--goal","5:镜像重复刚才的高拳变掌")
        self.tool("finish","过栏甲","--prompt",src)
        s=self.tool("start","过栏乙","--from","过栏甲","--text","只调开头光线","--shots","1")
        self.assertIn("镜头5：",s)
        self.assertIn("认出是同一招",s)
        self.assertNotIn("认出是同一招",self.tool("start","过栏丙","--parent",src,"--shots","1","--text","只调开头光线"))
        for other in ("镜像重复了衣纹，下一镜拳头打过来。","另一人故意不重复刚才的拳法。","单手快速重复出拳。"):
            self.assertNotIn("认出是同一招", self.tool("--text",other,script="scripts/read.py"))

    def test_delta_reorder_and_pages(self):
        src=self.draft("整改对照.txt","天亮。\n镜头1：门外。\n镜头3：留白。")
        self.tool("start","整改对照","--parent",src,"--text","重排全段")
        many="天黑。\n"+"\n".join(f"镜头{i}：窗外第{i}扇木门"+"开了又关。"*20 for i in range(1,10))
        out=self.tool("finish","整改对照","--prompt",self.draft("整改成稿.txt",many))
        self.assertIn("--changes",out)
        complete=self.pages(self.tool("show","整改对照","--changes","--page-bytes","500"))
        self.assertGreater(len(complete),1)
        body="".join(complete)
        for text in [*src.read_text().splitlines(),*many.splitlines()]:
            self.assertIn(text,body)
        self.tool("start","无变化","--parent",src,"--text","核对全稿")
        self.assertIn("正文相同",self.tool("finish","无变化","--prompt",src))
        self.assertIn("正文相同",self.tool("show","无变化","--changes"))

    def test_previous_goals_and_stale_links(self):
        body="\n".join(f"镜头{i}：第{i}扇木门。" for i in range(1,8))
        f=self.draft("不传候选.txt",body)
        fixed="门要能看清";paired="1,7:同一声敲门";option="建议让灯光闪烁"
        self.tool("start","选择甲","--text","写七扇门","--goal",fixed,"--goal",paired,"--topic",option)
        self.tool("finish","选择甲","--prompt",f)
        local=self.tool("start","选择乙","--from","选择甲","--shots","1","--text","注意留白")
        self.assertIn("镜头7：",local)
        self.assertNotIn(option,local)
        self.tool("start","选择丙","--from","选择甲","--text","重排全段")
        self.tool("finish","选择丙","--prompt",f)
        stale=self.tool("start","重排接手","--from","选择丙","--text","开场亮一点","--shots","1")
        self.assertNotIn("镜头7：",stale)
        self.assertIn("旧镜号",stale)
        self.assertIn(paired,stale)
        self.tool("start","未确认候选","--from","选择乙","--text","继续",ok=False)
        change=["start","分别更新","--from","选择甲","--shots","1","--text","不再呼应","--reset","goal","--goal",fixed]
        self.tool(*change,ok=False)
        updated=self.tool(*change,"--because","用户撤掉呼应，保留门的可见性")
        self.assertIn(fixed,updated)
        self.assertNotIn(paired,updated)
        self.assertNotIn("镜头7：",updated)


    def test_whole_revision_vfx(self):
        f=self.draft("变形原稿.txt","镜头1：问{去哪里}。\n镜头2：人慢慢消失，身体从边缘碎开。")
        out=self.tool("start","变形全稿","--text","重做整段，听者的反应再藏一点。","--parent",f)
        for item in ("【对白】","【反应】","【特效】"):
            self.assertIn(item,out)
        for text in ("人影从画面边缘消失，原来她回屋了。","一块玻璃从边缘碎开，身后有人捡起来。"):
            self.assertNotIn("【特效】",self.tool("--text",text,script="scripts/read.py"))


    def test_unusable_reuse_and_changes(self):
        hdr="共用设定　雨后的屋檐。"
        s=self.draft("头尾原稿.txt",hdr+"\n镜头1：一把折伞。\n门后还有一张湿车票。\n镜头2：一辆小车。")
        note=self.draft("头尾补件.txt","伞边一直滴着水。")
        self.tool("start","头尾甲","--text","下雨之后","--note",note)
        self.tool("finish","头尾甲","--prompt",s)
        args=["--text","只改门口","--from","头尾甲","--shots","1"]
        fresh=self.tool("start","头尾乙",*args)
        token=re.search(r"才用 --seen (\S+)",fresh)[1]
        again=self.tool("start","头尾丙",*args,"--seen",token)
        self.assertNotIn(hdr,again)
        self.assertIn("门后还有一张湿车票",again)
        broken="".join(self.pages(self.tool("start","无效标记",*args,"--seen","过期/截断","--page-bytes","600")))
        self.assertIn(hdr,broken)
        self.assertIn("伞边一直滴着水",broken)
        whole=self.tool("start","局部转全稿","--from","头尾甲","--text","全稿重写","--seen",token)
        self.assertIn(s.read_text(),whole)
        note.write_text("改为伞边不沾水。")
        self.assertIn("继承的原件已变化",self.tool("start","补件更新",*args,"--seen",token,ok=False))
        changed=self.tool("start","补件更新",*args,"--seen",token,"--reset","note",
                          "--because","用户确认采用新补件","--note",note)
        self.assertIn(hdr,changed)
        self.assertIn("伞边不沾水",changed)
        self.assertNotIn("伞边一直滴着水",changed)


    def test_story_link_focus(self):
        # 四个位置分别改，同一件事不能因为写法不同而丢掉另一边。
        body=("镜头1：拭窗。\n镜头2：长袖一抬。\n镜头3：他从臂下看见那只手。"
              "\n镜头4：掌心砸在地上。\n镜头5：关窗。\n镜头6：灯下。\n镜头7：远山。"
              "\n镜头8：徒弟也从底下向上一托，师父的脚离开地面。"
              "\n镜头9：两人走远。\n镜头10：窗边只剩雨。")
        goal="客人尚未发现窗内的人"
        link="2-4,8:师徒易位，观众要认出是同一招回敬，先误判再看见真正的落点"
        spare="1,10:窗外的雨接住开场的寂静"
        self.tool("start","两次出手","--text","设计这段交手","--goal",goal,"--topic","窗边闪过火花")
        rec=json.loads(self.tool("finish","两次出手","--prompt",self.draft("两次出手.txt",body),
                                 "--link",link,"--link",spare,"--json"))
        self.assertEqual(rec["goals"],[goal])
        self.assertEqual((self.records/"稿件/两次出手.txt").read_text(),body)
        self.assertEqual(len(rec["links"]),2)
        self.assertIn(link,self.tool("show","两次出手","--goals"))
        for n in (2,3,4,8):
            name="单改"+str(n)
            raw="".join(self.pages(self.tool("start",name,"--from","两次出手","--text","这处慢一点","--shots",str(n))))
            self.assertIn(link,raw)
            self.assertNotIn(spare,raw)
            self.assertNotIn("窗边闪过火花",raw)
            for m in (2,3,4,8):
                self.assertIn(f"镜头{m}：",raw)
            self.assertIn("认出是同一招",raw)
            self.assertIn(f"只改 {n}",raw)
        far=self.tool("start","与招无关","--from","两次出手","--text","远山亮点","--shots","7")
        self.assertNotIn(link,far)
        self.assertNotIn("长袖一抬",far)
        self.assertNotIn("认出是同一招",far)
        wrong=self.draft("越界联动.txt",body.splitlines()[2]+"\n"+body.splitlines()[7])
        self.assertIn("越权",self.tool("finish","单改3","--patch",wrong,ok=False))
        new=self.draft("联动换字.txt","镜头3：半空的手挡住了眉梢。")
        out=self.tool("finish","单改3","--patch",new)
        self.assertIn("D1",out)
        self.assertNotIn(spare,out)
        again=self.tool("start","打完回头改","--from","单改3","--shots","8","--text","这次再快点")
        self.assertIn("半空的手挡住了眉梢",again)
        self.assertIn(link,again)

    def test_story_remap(self):
        lines=["纸船沉下去。","他向岸上走。","车开走。","柜子。","窗边。","指尖冒出一滴水。","灯灭。"]
        def body(seq):
            return "\n".join("镜头"+str(n)+"："+v for n,v in enumerate(seq,1))
        self.tool("start","纸船","--text","七镜","--goal","有意藏着","--goal","1,6:让水把两次选择连起来")
        self.tool("finish","纸船","--prompt",self.draft("水原.txt",body(lines)),
                  "--link","1,6:第一镜沉没，最后指尖才有证据")
        self.tool("start","新位置","--from","纸船","--text","整段重新排序")
        lines[5],lines[6]=lines[6],lines[5]
        t=self.draft("新顺序.txt",body(lines))
        rec=json.loads(self.tool("finish","新位置","--prompt",t,"--json"))
        self.assertIn("1,7:",self.tool("show","新位置","--goals"))
        back=self.tool("start","挪后接手","--from","新位置","--shots","1","--text","纸船再快点")
        self.assertIn("镜头7：指尖",back)
        self.assertNotIn("镜头6：灯灭",back)
        self.tool("start","改写证据","--from","纸船","--text","重排重写")
        lines[6]="手心流淌水珠。"
        p=self.draft("另处水珠.txt",body(lines))
        self.tool("finish","改写证据","--prompt",p)
        unknown=self.tool("start","暂缓定位","--from","改写证据","--shots","1","--text","先改一处")
        self.assertIn("待对",unknown)
        self.assertNotIn("镜头6：灯灭",unknown)
        self.tool("start","确认新位置","--from","纸船","--text","重写整段")
        self.tool("finish","确认新位置","--prompt",p,"--map","D1=1,12",ok=False)
        self.tool("finish","确认新位置","--prompt",p,"--map","D1=1,7","--map","G2=1,7")
        again=self.tool("start","证据落定","--from","确认新位置","--shots","1","--text","调一下光")
        self.assertIn("镜头7：手心流淌水珠。",again)
        self.assertNotIn("旧镜号",again)
        self.assertIn("1,7:让水",again)
        self.assertIn("1,7:第一镜",again)
        # 仅撤一条不允许抹掉其他目标。撤回局部关系也不传给另一个分支。
        base=["start","撤一条","--from","确认新位置","--shots","1","--text","取消后面的水","--drop","G2","--drop","D1"]
        self.tool(*base,ok=False)
        updated=self.tool(*base,"--because","用户明确撤掉水的联系，保留原来藏信息的要求")
        self.assertIn("有意藏着",updated)
        self.assertNotIn("1,7:让水",updated)
        self.assertNotIn("第一镜沉没",updated)
        self.assertNotIn("镜头7：",updated)
        self.assertIn("1,7:让水",self.tool("show","确认新位置","--goals"))

    def test_story_fallback_and_explicit(self):
        pairs=("镜头1：固定机位，玻璃缝里一道细长白光，压住门边的影子。\n"
               "镜头2：走了。\n镜头3：电车。\n镜头4：雨。\n镜头5：灯亮。\n"
               "镜头6：还是那声风响，一道细长白光，压住门边的影子。")
        p=self.draft("旧稿换词.txt",pairs)
        local=self.tool("start","无记录联读","--parent",p,"--shots","1","--text","改开场")
        self.assertIn("镜头6：",local)
        self.assertIn("疑似",local)
        other=self.draft("光影另版.txt",pairs.replace("还是那声风响，一道细长白光，压住门边的影子","他的手落下来"))
        pointed=self.tool("start","中文远镜","--parent",other,"--shots","1","--text","跟第六镜同看。")
        self.assertIn("镜头6：他的手",pointed)
        self.assertEqual(shot_targets.mentioned("看第八至十镜，还有第二十一镜，留二十一秒"),{8,9,10,21})
        self.assertFalse(shot_targets.mentioned("保留二十一秒，镜头三秒，三镜够了"))
        s=self.draft("同一摄影.txt","镜头1：固定机位正面中景，收起画笔。\n镜头2：灯灭。\n镜头3：风声。\n镜头7：固定机位正面中景，他又一次打开开关。")
        self.assertNotIn("镜头7：",self.tool("start","误连机位","--parent",s,"--shots","1","--text","换笔。"))


    def test_handoff_project(self):
        # 只同步项目目录和可分发的两技能包，未复制会话、任务、报告或上次改动许可。
        folder=self.folder/"项目 甲"
        folder.mkdir()
        asset=self.draft("项目 甲/雨景.dat","素材原件")
        note=self.draft("项目 甲/导演记事.txt","水面有雨。")
        asks=self.draft("项目 甲/原要求.txt","R1 | 1 | 两次钟声 | 钟 | 有效")
        stop=self.draft("项目 甲/避用.txt","舍弃的画面")
        body="镜头1：钟楼。\n镜头2：一把伞。\n镜头3：鞋尖。\n镜头4：石板。\n镜头5：水声。\n镜头6：她说{等我}。"
        self.tool("start","雨声源稿","--text","对白，换气","--goal","1,6:时间紧迫","--lock","一把伞","--quote","等我",
                  "--asset",asset,"--note",note,"--asks",asks,"--avoid",stop,"--target","任意新平台")
        self.tool("finish","雨声源稿","--prompt",self.draft("原钟声.txt",body),"--link","1,6:报时之后的承诺")
        self.tool("start","雨声采用","--from","雨声源稿","--shots","1","--text","临时指令A","--partial",
                  "--voice-authorized","--topic","临时线索B")
        self.tool("finish","雨声采用","--prompt",self.draft("改钟声.txt","镜头1：钟楼上慢慢浮起薄雾。"))
        cmd=["handoff","雨声采用","--to",folder]
        self.tool(*cmd,ok=False)
        go=[*cmd,"--adopted","制作记录已确认单镜合回版"]
        self.tool(*go)
        sheet=folder/"雨声采用.接稿"/"接稿.json"
        first=sheet.read_bytes()
        self.tool(*go,ok=False)
        self.assertEqual(sheet.read_bytes(),first)
        self.assertEqual({p.name for p in sheet.parent.iterdir()},{"接稿.json","底稿.txt"})
        self.assertEqual((sheet.parent/"底稿.txt").read_text(),body.replace("钟楼","钟楼上慢慢浮起薄雾"))
        for key in (str(self.folder),"临时指令A","临时线索B","voice_authorized","partial","--seen","receipt_id","session_id"):
            self.assertNotIn(key,first.decode())
        fresh=self.folder/"另一个助手"
        for file in health.index(self.kit):
            dest=fresh/file
            dest.parent.mkdir(exist_ok=True,parents=True)
            shutil.copy2(self.kit/file,dest)
        shutil.copy2(self.kit/health.MANIFEST,fresh/health.MANIFEST)
        self.assertFalse((fresh/"本机记录").exists())
        def remote(*args,**kw):
            return self.tool(*args,script=fresh/health.NAMES[0]/"scripts"/"video.py",**kw)
        copied=self.folder/"新位置 乙"
        shutil.copytree(folder,copied)
        packet=copied/sheet.parent.name
        start=["start","另一台","--handoff",packet,"--shots","6","--text","话快一点"]
        remote(*start,"--from","雨声采用",ok=False)
        output=remote(*start)
        for term in ("报时之后的承诺","1,6:时间紧迫","镜头1：钟楼上慢慢浮起薄雾。","{等我}","两次钟声","任意新平台","水面有雨。",str(copied/"雨景.dat"),"--patch"):
            self.assertIn(term,output)
        self.assertNotIn(str(folder),output)
        self.assertNotIn("已获准改发声内容",output)
        remote("finish","另一台","--patch",self.draft("越权换词.txt","镜头6：她说{等她}。"),ok=False)
        remote("finish","另一台","--patch",self.draft("接好.txt","镜头6：她低声说{等我}。"))
        remote("verify","另一台")
        again=remote("start","接力","--from","另一台","--shots","1","--text","再改雨")
        self.assertIn("镜头6：她低声说",again)
        self.assertIn("报时之后的承诺",again)
        txt=packet/"底稿.txt"
        self.assertIn("报时之后的承诺",remote("start","直接找到底稿","--parent",txt,"--shots","6","--text","再看"))
        (copied/"雨景.dat").write_text("另一张")
        remote("start","素材变","--handoff",packet,"--text","重看",ok=False)
        (copied/"雨景.dat").write_text("素材原件")
        (packet/"接稿.json").write_text(first.decode().replace("时间紧迫","从容自在"))
        remote("start","改了关系","--handoff",packet,"--text","继续",ok=False)
        remote("verify","另一台",ok=False)
        (packet/"接稿.json").write_bytes(first)
        txt.write_text("镜头1：底稿已改。")
        remote("start","改了原稿","--handoff",packet,"--text","继续",ok=False)

    def test_handoff_rebind(self):
        room=self.folder/"异地"
        room.mkdir()
        note=self.draft("外部约定.txt","昏暗")
        self.tool("start","借光","--note",note,"--text","写灯光")
        self.tool("finish","借光","--prompt",self.draft("借光.txt","镜头1：灯下。"))
        cmd=["handoff","借光","--to",room,"--adopted"]
        self.tool(*cmd,"  ",ok=False)
        self.tool(*cmd,"明确采用")
        doc=room/"借光.接稿"/"接稿.json"
        self.assertNotIn(str(self.folder),doc.read_text())
        same=self.draft("改名说明.txt","昏暗")
        wrong=self.draft("错误补件.txt","明亮")
        new=["start","外部原件","--handoff",doc,"--text","接稿"]
        self.assertIn("--note",self.tool(*new,ok=False))
        self.tool(*new,"--note",wrong,ok=False)
        self.assertIn("昏暗",self.tool(*new,"--note",same))
        self.assertIn("明亮",self.tool("start","新补件",*new[2:],"--note",wrong,"--reset","note",
                                      "--because","已获准替换说明"))
        (doc.parent/"asks.txt").write_text("R1 | 1 | 不明要求 | 天亮 | 有效")
        self.tool("start","多出清单",*new[2:],"--note",same,ok=False)


    def test_later_goals_and_declined_echo(self):
        old="镜头1：掌心盖住门环上的铜锈。\n镜头2：树。\n镜头3：山。\n镜头4：船。\n镜头5：他又一次把掌心盖住门环上的铜锈。"
        p=self.draft("门环甲.txt",old)
        d="1,5:门环的铜锈留下来过的证据"
        self.tool("start","门环甲","--text","从未回家到常来，推门两次","--goal","先别揭晓")
        self.tool("finish","门环甲","--prompt",p,"--link",d)
        args=["--shots","1","--text","第一处先改眼神。"]
        out=self.tool("start","门环乙","--from","门环甲",*args,"--drop","D1")
        self.assertNotIn("镜头5：",out)
        self.assertNotIn(d,out)
        self.tool("finish","门环乙","--patch",self.draft("门环乙.txt",old.splitlines()[0]))
        after=self.tool("start","门环丙","--from","门环乙",*args)
        self.assertNotIn("镜头5：",after)
        seen=self.tool("start","门环丁","--from","门环乙",*args,"--also","5")
        self.assertIn("镜头5：",seen)
        self.assertIn("镜头5：",self.tool("start","门环戊","--from","门环乙","--text","请同看第五镜","--shots","1"))
        self.assertIn(d,self.tool("show","门环甲","--goals"))

    def test_goal_on_finish(self):
        cmd=["start","补效果","--text","先让人误读，后来才认出老师，别让她哭。"]
        raw=self.tool(*cmd)
        self.assertIn("--goal",raw)
        p=self.draft("补效果稿.txt","镜头1：年轻人放下钥匙。\n镜头2：掌心见粉笔灰。")
        line="先以为是家人，末尾看懂是老师"
        goal="1,2:"+line
        f=["finish","补效果","--prompt",p,"--link","1,2:钥匙和粉笔灰前后反转"]
        self.tool(*f,"--goal","  ",ok=False)
        done=json.loads(self.tool(*f,"--goal",line,"--map","G1=1,2","--goal","她没有哭","--json"))
        self.assertEqual(done["goals"],[goal,"她没有哭"])
        self.assertEqual(len(done["links"]),1)
        self.assertIn(goal,self.tool("show","补效果","--goals"))
        self.assertIn("G2",self.tool("show","补效果","--goals"))
        s=self.tool("start","沿用补充","--from","补效果","--shots","2","--text","再浓一点")
        self.assertIn(goal,s)
        self.assertIn("她没有哭",s)
        self.assertIn("钥匙和粉笔灰",s)
        self.assertNotIn(line,self.tool("start","只撤一处","--from","补效果","--text","取消误会",
            "--drop","G1","--drop","D1","--shots","2","--because","改成从一开始就知道了"))
        self.tool("start","单调操作","--task","操作","--text","向左拖")
        self.tool("finish","单调操作","--prompt",p,"--goal","错误的记载",ok=False)

    def test_unrelated_links_and_validation(self):
        body="\n".join("镜头"+str(n)+"：第"+str(n)+"处。" for n in range(1,11))
        p=self.draft("三条.txt",body)
        self.tool("start","三条","--text","三个反差放在这一段")
        args=["finish","三条","--prompt",p]
        for value in ("1:单个","1,1:重复","1-4,2-5:重合","2,80:不存在","2,4: ","2,8"):
            self.tool(*args,"--link",value,ok=False)
        for code in ("D7=1,4","G1=1,8","D0=2,3","G0=2","D2=1-3,1"):
            self.tool(*args,"--map",code,ok=False)
        self.tool(*args,"--link","1,5:甲乙","--link","5,10:乙丙","--link","7-9:风渐渐大了")
        a=self.tool("start","不级联","--from","三条","--shots","1","--text","这盏灯亮点")
        self.assertIn("镜头5：",a)
        self.assertIn("甲乙",a)
        self.assertNotIn("乙丙",a)
        self.assertNotIn("风渐渐大了",a)
        self.assertNotIn("镜头10：",a)
        b=self.tool("start","两处直连","--from","三条","--shots","5","--text","这边暗下去")
        self.assertIn("镜头1：",b)
        self.assertIn("镜头10：",b)
        self.assertNotIn("风渐渐大了",b)
        self.assertIn("风渐渐大了",self.tool("start","单段","--from","三条","--shots","8","--text","有人走过。"))
        self.tool("start","换设计","--from","三条","--drop","D3","--shots","3","--text","换成月光")
        rec=json.loads(self.tool("finish","换设计","--prompt",p,"--link","3,9:呼应月光","--json"))
        self.assertIn("D4",rec['links'])
        self.assertNotIn("D3",rec['links'])


    def test_drop_design_at_finish_and_binding(self):
        # 取到原稿后才看出旧拍法不成立。别让旧说明继续跟着新版，也不能从这里撤用户要求。
        s="镜头1：他摊开左手。\n镜头2：掌心有水。"
        p=self.draft("水纹.txt",s)
        self.tool("start","水纹","--text","故意留白。","--goal","让人记住他")
        self.tool("finish","水纹","--prompt",p,"--link","1,2:手背与掌心")
        self.tool("start","露出手心","--from","水纹","--shots","1","--text","手指松开")
        args=["finish","露出手心","--prompt",p]
        self.tool(*args,"--drop","G1",ok=False)
        self.tool(*args,"--drop","D1","--map","D1=1,2",ok=False)
        self.tool(*args,"--drop","D1")
        self.assertNotIn("手背与掌心",self.tool("show","露出手心","--goals"))
        out=self.tool("start","放下手","--from","露出手心","--shots","2","--text","灯亮")
        self.assertIn("让人记住他",out)
        self.assertNotIn("手背与掌心",out)
        self.assertIn("手背与掌心",self.tool("show","水纹","--goals"))
        self.tool("start","水纹另案","--from","水纹","--text","换第一个动作","--shots","1")
        rec=json.loads(self.tool("finish","水纹另案","--prompt",p,"--drop","D1",
                                 "--link","1,2:先听见再看见","--json"))
        self.assertEqual(rec["links"],{"D2":"1,2:先听见再看见"})
        # 严格审绑定正文外的设计与效果。条件变了，上次的核对无效。
        brief=self.draft("水纹核对要求.txt","取景按两处核。")
        self.tool("start","水纹证据","--text","故意留白","--brief",brief)
        proof=["finish","水纹证据","--prompt",p,"--json"]
        bindings=[]
        for opts in ([],["--link","1,2:遮住手心"],["--link","1,2:看清手心"],["--goal","看清手心"]):
            result=json.loads(self.tool(*proof,*opts,ok=False))
            self.assertFalse(result["ready"])
            bindings.append(result["binding"])
        self.assertEqual(len(set(bindings)),4)


    def test_older_grouped_effect(self):
        # 旧任务只有分段效果。两镜各有两处独有的短语，后段另明确要呼应前面。
        body=("镜头1：雨。\n镜头2：翻开攥紧的手心，拇指轻轻点两下。\n镜头3：孩子停住。"
              "\n镜头4：气息松开。\n镜头5：远山。\n镜头6：车停。\n镜头7：细雨。\n"
              "镜头8：风铃。\n镜头9：她翻开攥紧的手心，拇指轻轻点两下。\n镜头10：门外。")
        p=self.draft("早期分段稿.txt",body)
        a="2-4:从紧张到放心"
        b="8-10:孩子长大后用手势呼应当初，换她去安抚别人"
        self.tool("start","初稿无设计表","--text","无台词","--goal",a,"--goal",b)
        self.tool("finish","初稿无设计表","--prompt",p)
        for n in (2,3,4,9):
            raw=self.tool("start","分段沿用"+str(n),"--from","初稿无设计表","--shots",str(n),"--text","手短暂停住。")
            for wanted in (2,3,4,9):
                self.assertIn(f"镜头{wanted}：",raw)
            self.assertIn("疑似",raw)
            self.assertIn(f"只改 {n}",raw)
        for k,c,d in (("无呼应",a,"8-10:长大后去河边"),("拒绝",a,"8-10:不要呼应前一段"),
                      ("重叠","1-10:余韵",b),("区间残缺","2-4:前段","8-12:呼应前段")):
            t=self.tool("start","旧稿"+k,"--parent",p,"--shots","3","--text","只调孩子眼神","--goal",c,"--goal",d)
            self.assertNotIn("镜头9：",t)
        self.assertNotIn("镜头9：",self.tool("start","同段之外","--from","初稿无设计表","--shots","1","--text","开头晴一点。"))
        self.assertNotIn("镜头2：",self.tool("start","后段其他","--from","初稿无设计表","--shots","10","--text","看看门外。"))
        self.assertNotIn("镜头9：",self.tool("start","已经撤走","--from","初稿无设计表","--shots","3","--text","留孩子自己",
            "--drop","G2","--because","用户撤回呼应"))


    def test_relation_evidence_not_a_new_assignment(self):
        # 远镜和既定要求照给。远处的背景、机位、声响不能把改光线变成写爆炸和对白。
        goal="6:爆炸后用全景交代岸边"
        lines="镜头1：桌面暗了一点。\n镜头2：门口。\n镜头3：屋内。\n镜头4：雨。\n镜头5：暗处。\n镜头6：全景，爆炸过后她轻声说{再见}。"
        p=self.draft("只看远镜.txt",lines)
        self.tool("start","暗光版","--text","光线、对白、爆炸","--goal",goal)
        self.tool("finish","暗光版","--prompt",p,"--link","1,6:天光变暗，到最后才看清缘由")
        args=["--from","暗光版","--text","第一镜的光再暗一点","--shots","1"]
        page=self.tool("start","光更暗",*args)
        self.assertIn("镜头6：全景",page)
        self.assertIn(goal,page)
        self.assertNotIn("【对白】",page)
        self.assertNotIn("【特效】",page)
        explicit=self.tool("start","主动找法",*args,"--also","6")
        self.assertIn("【对白】",explicit)
        self.assertIn("【特效】",explicit)
        self.assertIn("【特效】",self.tool("start","明确要写爆炸",*args,"--topic","爆炸"))
        self.assertNotIn("【特效】",read.selected([],"狂风起。不要拍成天灾爆炸。"))
        self.assertIn("【特效】",read.selected([],"爆炸别拍成火球，保留冲击。"))
        self.assertIn("【特效】",read.selected([],"不要拍成天灾爆炸，但有一束闪电。"))
        self.assertIn("【特效】",read.selected([],"她无意引发爆炸。"))
        self.assertIn("【特效】",read.selected([],"别拍成没有爆炸。"))


    def test_handoff_new_feedback_and_safety(self):
        from job_files import fingerprint
        project=self.folder/"确认稿专用"
        project.mkdir()
        source=self.draft("确认稿专用/参照.txt","原件")
        text=self.draft("新确认原稿.txt","镜头1：风车停住。\n镜头2：收帆。")
        self.tool("start","慢慢来","--text","有风。","--note",source,"--goal","风先停住")
        self.tool("finish","慢慢来","--prompt",text,"--link","1,2:船帆跟着落下")
        cmd=["handoff","慢慢来","--adopted","用户确认本次采用","--goal","2:收起后留点余味"]
        self.tool(*cmd,"--to",self.root,ok=False)
        self.tool(*cmd,"--to",project)
        pack=project/"慢慢来.接稿"
        doc=pack/"接稿.json"
        self.assertNotIn("余味",self.tool("show","慢慢来","--goals"))
        request=["--handoff",pack,"--text","微调收尾","--shots","2"]
        out=self.tool("start","借项目记录",*request)
        self.assertIn("收起后留点余味",out)
        self.assertIn("风先停住",out)
        self.assertIn("船帆跟着落下",out)
        initial=json.loads(doc.read_bytes())
        for rel in ("../参照.txt","/参照.txt",r"C:\参照.txt","管道/../参照.txt"):
            record=dict(initial['record'],sources=json.loads(json.dumps(initial['record']['sources'])))
            record["sources"]["note"][0]["relative"]=rel
            doc.write_text(json.dumps(dict(record=record,id=fingerprint(record))))
            self.assertIn("路径",self.tool("start","路径异常",*request,ok=False))
        doc.write_text(json.dumps(initial))
        # 同文不同名的接稿目录不能冒充已登记的另一版。
        copied=project/"另一个版本.接稿"
        shutil.copytree(pack,copied)
        self.tool("start","错版本","--handoff",copied,"--text","修改",ok=False)
        try:
            (project/"绕行").symlink_to(pack,target_is_directory=True)
        except (OSError,NotImplementedError):
            return
        self.tool("start","链接目录","--handoff",project/"绕行","--text","修改",ok=False)


    def test_format_is_not_platform(self):
        simple=self.draft("无分区短稿.txt","【分镜】\n镜头1（0-4秒）：一盏灯下，店员站着。")
        for i,site in enumerate(("即梦","Seedance 2.5","即梦 Seedance 2.6 Flash 720P","可灵 4.5","即梦 普通 HappyWan 480P")):
            n="段名自由"+str(i)
            self.tool("start",n,"--target",site,"--text","店员等人。","--total","4")
            r=json.loads(self.tool("finish",n,"--prompt",simple,"--preview","--json"))
            self.assertTrue(r["can_finish"])
            self.assertNotIn("legacy",r)
            self.assertFalse(r["ready"])
            self.assertFalse((self.records/"稿件"/(n+".txt")).exists())
        self.assertIn("百炼",read.platform("即梦 普通 HappyWan 480P"))
        self.assertIn("方舟",read.platform("即梦 Seedance 2.6 Flash 720P"))
        self.assertNotIn("方舟",read.platform("即梦 Seedance 2.8"))
        self.tool("start","指定旧模板","--target","即梦","--text","模板不变","--format","结构式")
        self.assertIn("缺少段落标题",self.tool("finish","指定旧模板","--prompt",simple,ok=False))

    def test_time_budget_and_preview(self):
        import deliver
        self.assertEqual(deliver.declarations("画面｜全长8秒，单镜头。"),[8])
        self.assertEqual(deliver.declarations("素材全长40秒，剪成短片。"),[])
        self.assertEqual(deliver.declarations("视频素材｜全长40秒，剪成短片。"),[])
        self.assertEqual(deliver.declarations("台词“全长40秒”"),[])
        n="先验后交"
        self.tool("start",n,"--text","15秒两镜","--total","15","--count","2")
        for i,span in enumerate(("20-40秒","0:10–0:40","20秒至40秒")):
            d=self.draft(f"超时{i}.txt","镜头1（0-2秒）：她站着。\n镜头2（"+span+"）：她走了。")
            self.assertIn("超出",self.tool("finish",n,"--prompt",d,"--preview",ok=False))
            self.assertFalse((self.records/"检查"/("交稿-"+n+".json")).exists())
        d=self.draft("间隔.txt","镜头1（0-3秒）：沿用源片20-40秒的颜色。\n镜头2（10-15秒）：她走了。")
        self.assertIn("仅预检",self.tool("finish",n,"--prompt",d,"--preview"))
        self.tool("finish",n,"--prompt",d)
        self.assertEqual((self.records/"稿件"/(n+".txt")).read_bytes(),d.read_bytes())
        self.tool("finish",n,"--prompt",d,ok=False)

    def test_voice_wording_and_scope(self):
        import platform_rules as pr
        def equal(a,b,site):
            left,right=pr.voice_pair(a,b,site,site)
            return left==right
        for site in ("","即梦","Seedance 2.6","可灵 4.5","HappyWan"):
            a="店员低声说：“等我。”"
            for b in ("店员站在门边，尾音放得很轻：“等我。”","店员顿了一下，“等我。”"):
                self.assertTrue(equal(a,b,site))
                self.assertFalse(equal(a,b.replace("等我","再等我"),site))
            for b in (a+a,a+"“等我。”",a.replace("。","！"),"字幕：“等我。”"):
                self.assertFalse(equal(a,b,site))
            self.assertFalse(equal("她说“走。”他说“我不走。”","他说“我不走。”",site))
            self.assertFalse(equal("甲：“来。”乙：“好。”","乙：“好。”甲：“来。”",site))
            self.assertTrue(equal("招牌写着“有空房”","招牌写着“客满”",site))
            self.assertTrue(equal("票上印着“明天。”","票上印着“今天。”",site))
            self.assertFalse(equal("店员说“明天。”","票上印着“明天。”",site))
            self.assertTrue(equal('店员说："等等。"','店员放下手，声音压得很低："等等。"',site))
            self.assertTrue(equal("她把“谁”字拖长","她把“来”字拖长",site))
        self.assertFalse(equal("她：「等我」","她：「走吧」","HappyWan"))
        self.assertTrue(equal("她：「<喘气>等我」","她：「<叹气>等我」","HappyWan"))

    def test_speaker_context(self):
        import continuity
        old="店员故作轻松地扬扬眉问"
        self.assertTrue(continuity.named_lead("店员放下杯子，故作轻松地扬扬眉问","店员",["店员"],old))
        self.assertFalse(continuity.named_lead("店员放下杯子，她故作轻松地扬扬眉问","店员",["店员"],old))
        a="镜头1：店员低声说：“门开了。”"
        parent=self.draft("开门底稿.txt",a)
        self.tool("start","门边声","--text","只改表演，保留对白。","--target","可灵 4.5",
                  "--parent",parent,"--shots","1","--quote","门开了。","--speaker","1:店员")
        for i,lead in enumerate(("客人看着店员说","店员转向客人，她说","店员站在门边，客人说","店员瞧着他，客人低声问","她轻声说")):
            t=self.draft(f"归属{i}.txt",a.replace("店员低声说",lead))
            r=json.loads(self.tool("finish","门边声","--patch",t,"--preview","--json",ok=False))
            self.assertFalse(r["can_finish"])
            self.assertTrue(r["resume"])
            self.assertTrue(any(w["name"]=="发声人" and w["check"] for w in r["draft_focus"]))
        t=self.draft("原词原人.txt",a.replace("店员低声说","店员把钥匙放下，声音压得很低"))
        r=json.loads(self.tool("finish","门边声","--patch",t,"--json"))
        self.assertTrue(r["ready"])
        notices=[w for w in r["draft_focus"] if w["name"]=="发声人"]
        self.assertEqual([w["check"] for w in notices],[False])

    def test_changed_speaker_note(self):
        original="镜头2（4-8秒）：近景，陈默站在门口低声说：“我不走了。”手还扶着门框。"
        base=self.draft("门边原话.txt",original)
        for mode,opts in (("有人名",["--quote","我不走了。","--speaker","1:陈默"]),
                          ("仅原话",["--quote","我不走了。"]),("未登记",[])):
            job="核归属"+mode
            self.tool("start",job,"--text","只改第2镜的表演，台词和说话人不动",
                      "--target","可灵 4.5","--parent",base,"--shots","2",*opts)
            for i,tail in enumerate(("对方低声说","老人笑着说","老人抬起头","声音压得很低")):
                with self.subTest(mode=mode,tail=tail):
                    patch=original.replace("门口低声说","门口，"+tail)
                    f=self.draft(job+str(i)+".txt",patch)
                    r=json.loads(self.tool("finish",job,"--patch",f,"--preview","--json"))
                    self.assertTrue(r["can_finish"])
                    self.assertNotIn("resume",r)
                    notes=[w for w in r["draft_focus"] if w["name"]=="发声人"]
                    self.assertEqual(len(notes),1)
                    note=notes[0]
                    self.assertFalse(note["check"])
                    self.assertEqual(note["shots"],[2])
                    self.assertIn("陈默站在门口低声说",note["body"])
                    self.assertIn(tail,note["body"])
            self.assertFalse((self.records/"稿件"/(job+".txt")).exists())
        long="陈默站在门口，"+("等了一会儿，"*9)+"声音压得很低"
        import continuity
        self.assertIn("陈默",next(continuity.heard(original.replace("陈默站在门口低声说",long),["我不走了。"]))[1])

    def test_brace_changes(self):
        a="镜头1：他抬起头，{三点见。}"
        base=self.draft("约定.txt",a)
        for j,site in enumerate(("HappyWan","可灵 4.5")):
            n=f"约定{j}"
            self.tool("start",n,"--parent",base,"--shots","1","--target",site,"--text","只改表演，台词不变。")
            for i,(s,words) in enumerate(((a.replace("三点","五点"),["三点见。","五点见。"]),
                    (a+"{我等你。}",["我等你。"]),(a.split("{")[0],["三点见。"]))):
                t=self.draft(f"待查{j}{i}.txt",s)
                r=json.loads(self.tool("finish",n,"--patch",t,"--preview","--json"))
                self.assertTrue(any(all(w in warning for w in words) for warning in r["warnings"]))
            n+="锁"
            self.tool("start",n,"--parent",base,"--shots","1","--target",site,"--text","只改表演",
                      "--quote","三点见。")
            self.assertIn("原话",self.tool("finish",n,"--patch",self.folder/f"待查{j}0.txt",ok=False))

    def test_focus_plain_scene(self):
        import draft_focus
        def hits(s):
            return {m.title for m,_,_ in read.pick([],draft_focus.focus_text(s))}
        for text in ("固定机位，台灯旁边渐渐暗下去。","机位在门边，夕阳的金光落在台阶上。",
                     "他双手把碟子托起来，递给对方。","两人只隔一拳，推开门。"):
            self.assertFalse(hits(text)&{"受力","运动","特效"},text)
        self.assertIn("运动",hits("固定机位换成跟拍。"))
        self.assertIn("受力",hits("推开门，他一拳打中对手。"))
        self.assertIn("特效",hits("台灯暗下去，一道光束炸开。"))
        raw="镜头1（0-5秒）：固定机位，台灯旁边渐渐暗下去。"
        self.tool("start","灯旁","--text","室内景。","--total","5","--count","1")
        r=json.loads(self.tool("finish","灯旁","--prompt",self.draft("灯旁.txt",raw),"--json"))
        self.assertFalse(any("时长声明" in x for x in r["warnings"]))
        self.assertTrue(any("上限" in x for x in r["checked"]))

    def test_switch_sound_not_words(self):
        before="镜头1：门卫说{到了。}<门轴一响>"
        after="镜头1：门卫说「到了。」{门轴一响}"
        parent=self.draft("门原.txt",before)
        self.tool("start","方舟稿","--text","门卫说话，听见门响","--target","方舟 Seedance 2.6",
                  "--quote","到了。","--speaker","1:门卫")
        self.tool("finish","方舟稿","--prompt",parent)
        self.tool("start","百炼稿","--text","换入口，台词与音效不变","--from","方舟稿","--target","百炼 HappyWan")
        d=self.draft("换写.txt",after)
        self.assertIn("换入口",self.tool("finish","百炼稿","--prompt",d))
        self.tool("start","门响改","--text","只改音效","--from","百炼稿","--shots","1")
        bad=self.draft("偷改声.txt",after.replace("到了。","走了。"))
        self.assertIn("原话",self.tool("finish","门响改","--patch",bad,ok=False))
        good=self.draft("改门.txt",after.replace("门轴一响","门铃声"))
        self.tool("finish","门响改","--patch",good)
        self.assertEqual((self.records/"稿件/门响改.txt").read_bytes(),good.read_bytes())

    def test_sound_scope_without_registered_quotes(self):
        a="镜头1：值班员：「收工。」{水声}"
        d=self.draft("值班员原声.txt",a)
        self.tool("start","水声","--target","HappyWan","--text","改环境声","--parent",d,"--shots","1")
        wrong=self.draft("改原话.txt",a.replace("收工。","开工。"))
        self.tool("finish","水声","--patch",wrong,ok=False)
        new=self.draft("改水声.txt",a.replace("水声","雨声"))
        self.tool("finish","水声","--patch",new)
        def hints(s):
            return read.run(read.parser().parse_args(["--text",s,"--target","HappyWan","--task","新稿"]))
        self.assertNotIn("【对白】",hints("{门框轻响}"))
        self.assertIn("【对白】",hints("值班员：「收工。」"))

    def test_reference_conditions_and_authority(self):
        m="镜头1：她在窗边等。\n镜头2：她转身。"
        scope="视频1只借机位，图1提供人物"
        self.tool("start","借摄影","--target","HappyWan","--task","操作","--mode","仅摄影","--untimed",
                  "--shot-seconds","3,5","--reference",scope,"--text","已定机位","--total","8")
        self.tool("finish","借摄影","--prompt",self.draft("借稿.txt",m))
        self.tool("start","借改","--from","借摄影","--shots","2","--text","换眼神","--voice-authorized")
        self.tool("finish","借改","--patch",self.draft("借改镜.txt","镜头2：她垂眼。"))
        u=self.folder/"摄影项目";u.mkdir()
        for old in ("借摄影","借改"):
            self.tool("handoff",old,"--to",u,"--adopted","仅隔离测试")
            packet=u/(old+".接稿")
            r=json.loads((packet/"接稿.json").read_bytes())["record"]
            self.assertNotIn("once",r)
            self.assertFalse(set(r["facts"]) & {"shots","operation","partial","voice_authorized","adjudicated","reference_checked"})
            self.assertEqual((r["facts"]["mode"],r["facts"]["shot_seconds"],r["facts"]["reference"]),("仅摄影","3,5",[scope]))
        self.assertIn(scope,self.tool("start","借摄影新","--handoff",packet,"--shots","1","--text","换表演"))
        self.tool("start","换摄影模型","--handoff",packet,"--target","可灵","--text","照旧",ok=False)
        self.tool("start","换摄影模核","--handoff",packet,"--target","可灵","--text","照旧","--reference-checked")
        self.tool("start","未复对","--from","借摄影","--reorder","2,1","--text","换序",ok=False)
        preview=self.tool("start","复对重排","--from","借摄影","--reorder","2,1","--text","两镜和切点一起调序","--reference-checked")
        self.assertIn("每镜秒数 5,3",preview)
        self.tool("finish","复对重排","--prompt",self.draft("复对.txt","镜头1：她转身。\n镜头2：她在窗边等。"))

    def test_repeated_overview_and_role(self):
        base="第一段，老人伸手扶住红门。\n镜头1：老人伸手扶住红门。\n镜头2：门没有动。"
        d=self.draft("对照总述.txt",base)
        patch=self.draft("改动作.txt","镜头1：老人退了一步。")
        self.tool("start","指出旧动作","--text","只改第一镜","--parent",d,"--shots","1")
        r=json.loads(self.tool("finish","指出旧动作","--patch",patch,"--preview","--json"))
        self.assertTrue(any("扶住红门" in x for x in r["warnings"]))
        self.assertEqual(d.read_text(encoding="utf8"),base)
        import revision
        note="声音：只有镜头1有对白。\n"
        self.assertFalse(list(revision.shared_context(note+base.splitlines()[1],note+"镜头1：他转过身。","1")))

    def test_short_feedback_and_counterexamples(self):
        self.assertIn("L168",read.selected([],"这一拳没有力量感"))
        self.assertNotIn("L168",read.selected([],"这段台词没有力量感"))
        self.assertNotIn("【特效】",read.selected([],"第二镜这一拳要更狠"))
        self.assertIn("【特效】",read.selected([],"这一拳打出两道拳影"))
        self.assertIn("【特效】",read.selected([],"第二镜光束熄灭"))
        self.assertNotIn("【特效】",read.selected([],"大厅顶灯熄灭"))
        self.assertNotIn("【受力】",read.selected([],"她做手语，指尖贴到左拳拳背。"))
        x=self.tool("--lesson","L164","--lesson","L165",script="scripts/read.py")
        self.assertEqual(["L164","L165"],re.findall(r"(?m)^L\d{3}",x))


if __name__=="__main__":
    unittest.main(verbosity=2)
