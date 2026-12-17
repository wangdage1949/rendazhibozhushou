# -*- coding: utf-8 -*-
"""内置 30 个音色目录（Edge-TTS 神经网络语音）

字段说明：
  key       本地唯一标识
  name      界面显示名
  voice     Edge-TTS ShortName
  gender    性别
  locale    语言区域
  rate      相对语速（百分比，整数）
  pitch     相对音调（Hz，整数）
  desc      适用场景说明
  tags      分组标签
"""
from __future__ import annotations

# rate / pitch 用字符串，符合 edge-tts 参数格式
VOICES: list[dict] = [
    # ---------- 普通话 · 女声 ----------
    dict(key="xiaoxiao_warm", name="晓晓 · 温柔女声", voice="zh-CN-XiaoxiaoNeural",
         gender="女", locale="普通话", rate="-5%", pitch="+0Hz",
         desc="最自然的中文女声，适合情感口播、种草、日常讲解", tags="普通话"),
    dict(key="xiaoxiao_news", name="晓晓 · 新闻播报", voice="zh-CN-XiaoxiaoNeural",
         gender="女", locale="普通话", rate="+10%", pitch="-2Hz",
         desc="语速偏快、字正腔圆，适合资讯、公告、活动规则播报", tags="普通话"),
    dict(key="xiaoxiao_slow", name="晓晓 · 慢速朗读", voice="zh-CN-XiaoxiaoNeural",
         gender="女", locale="普通话", rate="-20%", pitch="+0Hz",
         desc="语速放慢，适合知识科普、睡前电台、需要听清的内容", tags="普通话"),
    dict(key="xiaoxiao_fast", name="晓晓 · 快速口播", voice="zh-CN-XiaoxiaoNeural",
         gender="女", locale="普通话", rate="+22%", pitch="+2Hz",
         desc="高语速，适合限时抢购、密集信息循环播报", tags="普通话"),
    dict(key="xiaoyi_lively", name="晓伊 · 活泼少女", voice="zh-CN-XiaoyiNeural",
         gender="女", locale="普通话", rate="+5%", pitch="+4Hz",
         desc="年轻活泼，适合美妆、零食、二次元类目", tags="普通话"),

    # ---------- 普通话 · 男声 ----------
    dict(key="yunxi_sunny", name="云希 · 阳光男声", voice="zh-CN-YunxiNeural",
         gender="男", locale="普通话", rate="+0%", pitch="+0Hz",
         desc="清爽年轻男声，适合数码、运动、男装类目", tags="普通话"),
    dict(key="yunxi_low", name="云希 · 低沉磁性", voice="zh-CN-YunxiNeural",
         gender="男", locale="普通话", rate="-6%", pitch="-12Hz",
         desc="压低音色，适合高客单、玉石文玩、深夜情感", tags="普通话"),
    dict(key="yunxi_teen", name="云希 · 少年感", voice="zh-CN-YunxiNeural",
         gender="男", locale="普通话", rate="+6%", pitch="+10Hz",
         desc="偏高偏快，适合潮玩、游戏、学生党产品", tags="普通话"),
    dict(key="yunjian_hot", name="云健 · 激昂解说", voice="zh-CN-YunjianNeural",
         gender="男", locale="普通话", rate="+12%", pitch="+4Hz",
         desc="情绪饱满，适合憋单、催单、冲刺氛围", tags="普通话"),
    dict(key="yunjian_calm", name="云健 · 沉稳旁白", voice="zh-CN-YunjianNeural",
         gender="男", locale="普通话", rate="-8%", pitch="-6Hz",
         desc="沉稳厚重，适合纪录片式讲解、品牌故事", tags="普通话"),
    dict(key="yunyang_pro", name="云扬 · 专业播音", voice="zh-CN-YunyangNeural",
         gender="男", locale="普通话", rate="+0%", pitch="+0Hz",
         desc="标准播音腔，适合品牌宣传、官方口播", tags="普通话"),
    dict(key="yunyang_radio", name="云扬 · 深夜电台", voice="zh-CN-YunyangNeural",
         gender="男", locale="普通话", rate="-10%", pitch="-4Hz",
         desc="慢速温和，适合情感陪伴、读书、助眠", tags="普通话"),
    dict(key="yunyang_sell", name="云扬 · 激情带货", voice="zh-CN-YunyangNeural",
         gender="男", locale="普通话", rate="+16%", pitch="+5Hz",
         desc="节奏紧凑有冲劲，适合大促场次循环喊话", tags="普通话"),
    dict(key="yunxia_child", name="云夏 · 童声", voice="zh-CN-YunxiaNeural",
         gender="男", locale="普通话", rate="+0%", pitch="+8Hz",
         desc="少年童声，适合母婴、玩具、亲子内容", tags="普通话"),

    # ---------- 方言 ----------
    dict(key="xiaobei_dongbei", name="晓北 · 东北幽默", voice="zh-CN-liaoning-XiaobeiNeural",
         gender="女", locale="东北话", rate="+2%", pitch="+0Hz",
         desc="东北口音，接地气，适合农产品、食品带货", tags="方言"),
    dict(key="xiaoni_shaanxi", name="晓妮 · 陕西明亮", voice="zh-CN-shaanxi-XiaoniNeural",
         gender="女", locale="陕西话", rate="+0%", pitch="+2Hz",
         desc="陕西口音，明亮爽快，适合地方特产", tags="方言"),

    # ---------- 粤语 ----------
    dict(key="hiugaai_hk", name="曉佳 · 粤语女声", voice="zh-HK-HiuGaaiNeural",
         gender="女", locale="粤语", rate="+0%", pitch="+0Hz",
         desc="港式粤语，适合港澳及广东市场", tags="粤语"),
    dict(key="hiumaan_hk", name="曉曼 · 粤语女声", voice="zh-HK-HiuMaanNeural",
         gender="女", locale="粤语", rate="-4%", pitch="+0Hz",
         desc="柔和粤语，适合美妆、生活类目", tags="粤语"),
    dict(key="wanlung_hk", name="雲龍 · 粤语男声", voice="zh-HK-WanLungNeural",
         gender="男", locale="粤语", rate="+0%", pitch="+0Hz",
         desc="粤语男声，适合数码、汽车、金融", tags="粤语"),

    # ---------- 台湾国语 ----------
    dict(key="hsiaochen_tw", name="曉臻 · 台湾女声", voice="zh-TW-HsiaoChenNeural",
         gender="女", locale="台湾国语", rate="+0%", pitch="+0Hz",
         desc="台湾腔女声，适合面向台湾市场", tags="台湾"),
    dict(key="hsiaoyu_tw", name="曉雨 · 台湾女声", voice="zh-TW-HsiaoYuNeural",
         gender="女", locale="台湾国语", rate="+4%", pitch="+2Hz",
         desc="清亮台湾腔，适合年轻客群", tags="台湾"),
    dict(key="yunjhe_tw", name="雲哲 · 台湾男声", voice="zh-TW-YunJheNeural",
         gender="男", locale="台湾国语", rate="+0%", pitch="+0Hz",
         desc="台湾腔男声，适合 3C、户外", tags="台湾"),

    # ---------- 多语言音色（同样能读中文，音色更"洋气"） ----------
    dict(key="ava_ml", name="Ava · 多语女声", voice="en-US-AvaMultilingualNeural",
         gender="女", locale="多语言", rate="+0%", pitch="+0Hz",
         desc="可读中文，音色通透高级，适合品牌调性内容", tags="多语言"),
    dict(key="emma_ml", name="Emma · 多语女声", voice="en-US-EmmaMultilingualNeural",
         gender="女", locale="多语言", rate="+0%", pitch="+0Hz",
         desc="温和知性，适合高端美妆、珠宝", tags="多语言"),
    dict(key="andrew_ml", name="Andrew · 多语男声", voice="en-US-AndrewMultilingualNeural",
         gender="男", locale="多语言", rate="+0%", pitch="+0Hz",
         desc="成熟男声，适合汽车、家居、3C", tags="多语言"),
    dict(key="brian_ml", name="Brian · 多语男声", voice="en-US-BrianMultilingualNeural",
         gender="男", locale="多语言", rate="+0%", pitch="+0Hz",
         desc="轻松随性，适合生活方式类内容", tags="多语言"),
    dict(key="william_ml", name="William · 多语男声", voice="en-AU-WilliamMultilingualNeural",
         gender="男", locale="多语言", rate="+0%", pitch="+0Hz",
         desc="澳式口音底子，读中文偏硬朗", tags="多语言"),
    dict(key="giuseppe_ml", name="Giuseppe · 多语男声", voice="it-IT-GiuseppeMultilingualNeural",
         gender="男", locale="多语言", rate="+0%", pitch="+0Hz",
         desc="欧陆质感，适合时尚、红酒、奢品", tags="多语言"),
    dict(key="hyunsu_ml", name="Hyunsu · 多语男声", voice="ko-KR-HyunsuMultilingualNeural",
         gender="男", locale="多语言", rate="+0%", pitch="+0Hz",
         desc="韩系男声，适合护肤、潮流", tags="多语言"),
    dict(key="thalita_ml", name="Thalita · 多语女声", voice="pt-BR-ThalitaMultilingualNeural",
         gender="女", locale="多语言", rate="+0%", pitch="+0Hz",
         desc="柔和偏甜，适合食品、母婴", tags="多语言"),
]

# ============================================================ 扩展音色（+100）
# 说明：Edge-TTS 原生中文只有 14 个声音，所以这里用「同一批底层声音 + 不同语速/音调」
# 组合出听感明显不同的人设。rate 为相对语速百分比，pitch 为音调偏移 Hz。

_BASE = {
    "xiaoxiao": ("晓晓", "zh-CN-XiaoxiaoNeural", "女", "普通话"),
    "xiaoyi":   ("晓伊", "zh-CN-XiaoyiNeural", "女", "普通话"),
    "yunxi":    ("云希", "zh-CN-YunxiNeural", "男", "普通话"),
    "yunjian":  ("云健", "zh-CN-YunjianNeural", "男", "普通话"),
    "yunyang":  ("云扬", "zh-CN-YunyangNeural", "男", "普通话"),
    "yunxia":   ("云夏", "zh-CN-YunxiaNeural", "男", "普通话"),
    "xiaobei":  ("晓北", "zh-CN-liaoning-XiaobeiNeural", "女", "方言"),
    "xiaoni":   ("晓妮", "zh-CN-shaanxi-XiaoniNeural", "女", "方言"),
    "hiugaai":  ("曉佳", "zh-HK-HiuGaaiNeural", "女", "粤语"),
    "hiumaan":  ("曉曼", "zh-HK-HiuMaanNeural", "女", "粤语"),
    "wanlung":  ("雲龍", "zh-HK-WanLungNeural", "男", "粤语"),
    "hsiaochen":("曉臻", "zh-TW-HsiaoChenNeural", "女", "台湾"),
    "hsiaoyu":  ("曉雨", "zh-TW-HsiaoYuNeural", "女", "台湾"),
    "yunjhe":   ("雲哲", "zh-TW-YunJheNeural", "男", "台湾"),
    "ava":      ("Ava", "en-US-AvaMultilingualNeural", "女", "多语言"),
    "emma":     ("Emma", "en-US-EmmaMultilingualNeural", "女", "多语言"),
    "andrew":   ("Andrew", "en-US-AndrewMultilingualNeural", "男", "多语言"),
    "brian":    ("Brian", "en-US-BrianMultilingualNeural", "男", "多语言"),
    "william":  ("William", "en-AU-WilliamMultilingualNeural", "男", "多语言"),
    "giuseppe": ("Giuseppe", "it-IT-GiuseppeMultilingualNeural", "男", "多语言"),
    "hyunsu":   ("Hyunsu", "ko-KR-HyunsuMultilingualNeural", "男", "多语言"),
    "thalita":  ("Thalita", "pt-BR-ThalitaMultilingualNeural", "女", "多语言"),
}

# (底层音色, 人设名, 语速%, 音调Hz, 适用场景)
_VARIANTS = [
    # ---- 晓晓（温柔女声）----
    ("xiaoxiao", "温柔轻语", -12, -3, "睡前陪伴、慢节奏口播，气声感强"),
    ("xiaoxiao", "知性主播", 3, -1, "知识科普、干货讲解，不抢节奏"),
    ("xiaoxiao", "甜美客服", 6, 6, "客服答疑、售后安抚"),
    ("xiaoxiao", "沉稳旁白", -8, -6, "纪录片式旁白、品牌故事"),
    ("xiaoxiao", "元气少女", 14, 10, "二次元、零食、学生党"),
    ("xiaoxiao", "成熟御姐", -4, -8, "高客单、珠宝、护肤"),
    ("xiaoxiao", "慢速催眠", -25, -4, "助眠、冥想、放松引导"),
    ("xiaoxiao", "快嘴促销", 30, 3, "限时抢购、密集播报"),
    ("xiaoxiao", "电台夜话", -15, -2, "情感陪伴、深夜电台"),
    ("xiaoxiao", "资讯播报", 12, 1, "新闻、公告、活动规则"),
    # ---- 云希（阳光男声）----
    ("yunxi", "清爽少年", 8, 8, "潮玩、游戏、校园"),
    ("yunxi", "磁性低音", -8, -14, "玉石文玩、深夜情感"),
    ("yunxi", "邻家哥哥", 0, 2, "生活分享、vlog 口播"),
    ("yunxi", "带货男声", 16, 4, "数码、运动、男装"),
    ("yunxi", "沉稳解说", -5, -8, "产品拆解、参数讲解"),
    ("yunxi", "电竞解说", 25, 6, "游戏、赛事、快节奏"),
    ("yunxi", "深夜电台", -14, -6, "情感树洞、夜读"),
    ("yunxi", "广告腔", 6, 2, "品牌广告、slogan 口播"),
    ("yunxi", "教学讲师", -3, -2, "课程讲解、操作演示"),
    ("yunxi", "哄睡低语", -22, -10, "助眠、ASMR 式口播"),
    # ---- 云扬（播音男声）----
    ("yunyang", "官方发布", 0, 0, "政策解读、官方公告"),
    ("yunyang", "纪录片旁白", -12, -5, "人文纪录、专题片"),
    ("yunyang", "品牌广告", 4, 2, "TVC、品牌宣传片"),
    ("yunyang", "沉稳长者", -16, -10, "大师讲解、非遗故事"),
    ("yunyang", "财经播报", 10, -2, "股市、财经、数据解读"),
    ("yunyang", "体育解说", 20, 5, "赛事、运动、激情解说"),
    ("yunyang", "有声书", -6, -3, "小说演播、历史故事"),
    ("yunyang", "深夜陪伴", -20, -7, "夜间电台、情感疏导"),
    ("yunyang", "严肃通告", 2, -6, "安全提示、规则宣读"),
    ("yunyang", "温和讲解", -4, 0, "教学、说明、导览"),
    # ---- 云健（激昂男声）----
    ("yunjian", "热血解说", 18, 8, "体育、赛事、燃点剪辑"),
    ("yunjian", "憋单喊话", 26, 6, "直播间憋单、催单"),
    ("yunjian", "战报播报", 12, 2, "战况、成绩、榜单"),
    ("yunjian", "男中音", -10, -10, "厚重旁白、企业宣传"),
    ("yunjian", "沧桑大叔", -14, -14, "农产品、老手艺、故事"),
    ("yunjian", "激情带货", 22, 10, "大促、秒杀、冲刺"),
    ("yunjian", "新闻男声", 5, 0, "资讯、快讯、简报"),
    ("yunjian", "情感男声", -8, -4, "情感、励志、夜话"),
    # ---- 晓伊（活泼女声）----
    ("xiaoyi", "元气少女", 12, 10, "美妆、零食、二次元"),
    ("xiaoyi", "撒娇甜妹", -2, 14, "撒娇、亲密互动"),
    ("xiaoyi", "活泼导购", 16, 6, "导购、推荐、讲解"),
    ("xiaoyi", "俏皮解说", 8, 8, "趣味科普、段子"),
    ("xiaoyi", "少女心事", -10, 4, "情感、树洞、日记"),
    ("xiaoyi", "可爱童声", 4, 16, "儿童内容、亲子"),
    ("xiaoyi", "明快播报", 14, 2, "活动播报、通知"),
    ("xiaoyi", "软糯轻语", -14, 2, "轻声细语、耳语"),
    # ---- 云夏（童声）----
    ("yunxia", "男童天真", 6, 14, "儿童故事、玩具"),
    ("yunxia", "少年朗读", 0, 6, "课文朗读、少年科普"),
    ("yunxia", "稚嫩童声", -6, 18, "低龄儿童、绘本"),
    ("yunxia", "活泼小男孩", 12, 12, "亲子互动、玩具体验"),
    # ---- 方言 ----
    ("xiaobei", "东北大姐", 4, 2, "东北口播、接地气带货"),
    ("xiaobei", "东北豪爽", -2, -8, "农产品、土特产"),
    ("xiaoni", "陕西爽朗", 6, 4, "地方特产、民俗"),
    ("xiaoni", "陕西慢板", -12, 0, "方言故事、慢节奏讲解"),
    # ---- 粤语 ----
    ("hiugaai", "港式甜妹", 4, 6, "港澳美妆、生活"),
    ("hiugaai", "港剧女声", -6, -2, "剧情解说、港风"),
    ("hiumaan", "粤语主播", 8, 0, "资讯、活动播报"),
    ("hiumaan", "粤语温柔", -10, 2, "情感、夜话"),
    ("wanlung", "粤语大叔", -8, -10, "汽车、金融、老香港"),
    ("wanlung", "粤语解说", 10, 2, "数码、赛事解说"),
    # ---- 台湾 ----
    ("hsiaochen", "台湾甜心", 6, 8, "美妆、生活、年轻客群"),
    ("hsiaochen", "台湾知性", -4, 0, "知识、职场、访谈"),
    ("hsiaoyu", "台湾少女", 10, 6, "潮流、零食、学生"),
    ("hsiaoyu", "台湾温柔", -12, 2, "情感、睡前"),
    ("yunjhe", "台湾男主播", 4, 0, "3C、户外、资讯"),
    ("yunjhe", "台湾磁性男", -8, -8, "汽车、家居、故事"),
    # ---- 多语言（可读中文）----
    ("ava", "通透女声", 0, 2, "品牌调性、高级感"),
    ("ava", "高级感", -6, -2, "奢品、珠宝、香水"),
    ("ava", "快节奏", 12, 2, "快剪、信息流"),
    ("ava", "低语呢喃", -16, -4, "耳语、氛围感"),
    ("emma", "知性女声", -2, 0, "高端美妆、访谈"),
    ("emma", "温柔女声", -10, 2, "护理、母婴、陪伴"),
    ("emma", "明快女声", 10, 4, "活动、促销、开场"),
    ("emma", "沉稳女声", -6, -6, "财经、法律、专业"),
    ("andrew", "商务男声", 0, -2, "企业、B 端、方案讲解"),
    ("andrew", "沉稳男声", -8, -8, "汽车、家居、地产"),
    ("andrew", "有力男声", 8, 4, "宣传片、发布会"),
    ("andrew", "低音男声", -12, -12, "高端、纪录片"),
    ("brian", "随性男声", 4, 2, "生活方式、闲聊"),
    ("brian", "生活感", 0, 0, "日常分享、vlog"),
    ("brian", "活力男声", 14, 6, "运动、户外、年轻"),
    ("brian", "夜话男声", -12, -4, "深夜、情感"),
    ("william", "硬朗男声", 0, -4, "工业、工具、硬核"),
    ("william", "稳重男声", -8, -8, "金融、保险、专业"),
    ("william", "明快男声", 10, 2, "资讯、快讯"),
    ("giuseppe", "时尚男声", 4, 2, "时尚、设计、奢品"),
    ("giuseppe", "优雅男声", -6, -2, "红酒、腕表、艺术"),
    ("giuseppe", "低沉男声", -10, -10, "高客单、氛围"),
    ("hyunsu", "韩系男声", 0, 2, "护肤、潮流、韩风"),
    ("hyunsu", "少年男声", 8, 8, "学生、游戏、潮玩"),
    ("hyunsu", "温柔男声", -8, 0, "陪伴、情感、夜读"),
    ("thalita", "甜美女声", 4, 6, "食品、母婴、甜系"),
    ("thalita", "柔和女声", -6, 2, "护理、家居、舒缓"),
    ("thalita", "轻快女声", 12, 4, "活动、开场、快剪"),
    # ---- 补足到 100 ----
    ("xiaoxiao", "客服标准", 8, 2, "标准客服话术、引导语"),
    ("xiaoxiao", "庄重女声", -6, -10, "典礼、颁奖、正式场合"),
    ("yunxi", "播客主理", -2, 0, "播客、访谈、长内容"),
    ("yunxi", "少年感加强", 12, 12, "校园、动漫、轻喜剧"),
    ("yunyang", "开奖播报", 14, 3, "抽奖、开奖、结果公布"),
    ("yunyang", "历史讲述", -14, -8, "历史、人文、故事会"),
    ("yunjian", "开业喊麦", 30, 12, "开业、店庆、现场"),
    ("yunjian", "低音炮", -16, -16, "硬核、汽车、机械"),
    ("xiaoyi", "童趣讲解", 2, 18, "儿童科普、绘本讲解"),
    ("xiaoyi", "职场女声", 0, -4, "职场、干货、教程"),    ("xiaoxiao", "相声捧哏", -2, -2, "接话、捧场、慢半拍，搭逗哏刚好"),
    ("xiaoxiao", "台湾甜心", -6, 4, "软糯撒娇、甜系带货"),
    ("xiaoxiao", "邻家姐姐", 2, 0, "日常分享、生活 vlog"),
    ("xiaoxiao", "情感树洞", -10, -4, "倾听、安慰、深夜陪聊"),
    ("xiaoxiao", "活动主持", 8, 2, "活动主持、流程串场"),
    ("xiaoxiao", "慵懒午后", -14, -2, "慢生活、家居、香氛"),
    ("xiaoyi", "二次元萌音", 10, 12, "动漫、游戏、谷子周边"),
    ("xiaoyi", "学生党", 6, 6, "校园、文具、零食"),
    ("xiaoyi", "元气打气", 16, 8, "加油、激励、开场"),
    ("xiaoyi", "撒娇卖萌", 4, 14, "宠物、母婴、可爱向"),
    ("xiaoyi", "少女电台", -8, 2, "睡前、少女心事"),
    ("xiaoyi", "甜妹喊单", 20, 6, "快节奏促销、福利场"),
    ("yunxi", "说唱青年", 22, 2, "嘻哈、潮流、快节奏，咬字利落"),
    ("yunxi", "相声逗哏", 18, 8, "抖包袱、调侃、快嘴"),
    ("yunxi", "校园学长", 4, 4, "校园、社团、青春"),
    ("yunxi", "数码极客", 10, 0, "数码、开箱、参数"),
    ("yunxi", "温柔男友", -8, -2, "陪伴、哄睡、情话"),
    ("yunxi", "广告配音", 6, 4, "品牌广告、slogan 口播"),
    ("yunjian", "硬汉解说", -6, -12, "汽车、机械、户外"),
    ("yunjian", "喊麦主持", 28, 10, "现场、店庆、气氛组"),
    ("yunjian", "体育解说", 20, 4, "赛事、健身、运动"),
    ("yunjian", "深夜男声", -16, -8, "夜读、情感、电台"),
    ("yunjian", "产品拆解", -2, -4, "评测、拆机、对比"),
    ("yunjian", "军武讲解", -10, -10, "军事、历史、硬核科普"),
    ("yunyang", "新闻播报", 6, 0, "正式播报、公告、规则"),
    ("yunyang", "纪录片旁白", -12, -6, "纪录片、人文、品牌片"),
    ("yunyang", "评书先生", -18, -8, "评书、故事会、章回体"),
    ("yunyang", "颁奖司仪", 2, 2, "典礼、颁奖、正式场合"),
    ("yunyang", "有声书", -6, -4, "小说、有声书、长内容"),
    ("yunyang", "财经解读", 4, -2, "财经、股市、专业解读"),
    ("yunxia", "少年音", 12, 14, "少年、动漫、轻喜剧"),
    ("yunxia", "邻家男孩", 2, 2, "日常、生活、vlog"),
    ("yunxia", "电竞解说", 26, 8, "游戏、赛事、快节奏"),
    ("yunxia", "温柔低语", -14, -6, "ASMR、哄睡、私语"),
    ("yunxia", "潮流穿搭", 8, 4, "潮牌、穿搭、球鞋"),
    ("yunxia", "搞笑段子", 14, 6, "段子、搞笑、整活"),
    ("xiaobei", "东北大姐", 6, -4, "接地气、家常、唠嗑"),
    ("xiaobei", "东北喊单", 22, 6, "促销、秒杀、气氛"),
    ("xiaobei", "东北幽默", 10, 2, "段子、搞笑、整活"),
    ("xiaobei", "东北温柔", -10, -2, "反差萌、陪伴"),
    ("xiaobei", "东北讲解", 0, 0, "产品讲解、测评"),
    ("xiaobei", "东北快嘴", 24, 8, "潮流、快节奏"),
    ("xiaoni", "陕西大姐", 4, -2, "接地气、地方特色"),
    ("xiaoni", "陕西讲解", 0, 0, "产品、科普"),
    ("xiaoni", "陕西喊单", 20, 4, "促销、活动"),
    ("xiaoni", "陕西温柔", -8, -2, "陪伴、慢节奏"),
    ("xiaoni", "陕西段子", 12, 4, "搞笑、整活"),
    ("xiaoni", "陕西故事", -12, -4, "故事、民俗"),
    ("hiugaai", "港风御姐", -4, -6, "港风、高客单"),
    ("hiugaai", "粤语甜妹", 6, 8, "甜系、零食"),
    ("hiugaai", "粤语主播", 4, 2, "带货、讲解"),
    ("hiugaai", "粤语夜话", -14, -2, "情感、电台"),
    ("hiugaai", "粤语快嘴", 24, 4, "促销、快节奏"),
    ("hiumaan", "港剧女主", -6, -2, "剧情、配音"),
    ("hiumaan", "粤语知性", 2, 0, "知识、访谈"),
    ("hiumaan", "粤语温柔", -12, -4, "陪伴、慢节奏"),
    ("hiumaan", "粤语活泼", 10, 6, "活泼、年轻向"),
    ("hiumaan", "粤语播报", 8, 2, "资讯、公告"),
    ("wanlung", "港片大佬", -8, -10, "硬汉、港片感"),
    ("wanlung", "粤语解说", 4, 0, "产品、赛事"),
    ("wanlung", "粤语电台", -14, -6, "夜话、情感"),
    ("wanlung", "粤语搞笑", 12, 4, "段子、整活"),
    ("wanlung", "粤语带货", 10, 2, "促销、讲解"),
    ("hsiaochen", "台湾甜心", -4, 6, "软糯、甜系"),
    ("hsiaochen", "台偶女主", -2, 2, "剧情、温柔"),
    ("hsiaochen", "台湾主播", 4, 4, "带货、讲解"),
    ("hsiaochen", "台湾知性", 0, 0, "知识、访谈"),
    ("hsiaochen", "台湾夜话", -12, -2, "情感、陪伴"),
    ("hsiaochen", "台湾活泼", 12, 8, "活泼、年轻"),
    ("hsiaoyu", "台湾少女", 8, 10, "少女、动漫"),
    ("hsiaoyu", "台湾温柔", -8, -2, "陪伴、慢节奏"),
    ("hsiaoyu", "台湾讲解", 2, 2, "产品、科普"),
    ("hsiaoyu", "台湾甜妹喊单", 18, 6, "促销、福利"),
    ("hsiaoyu", "台湾故事", -10, -4, "故事、绘本"),
    ("hsiaoyu", "台湾活力", 14, 6, "活动、开场"),
    ("yunjhe", "台偶男主", -4, 2, "剧情、温柔"),
    ("yunjhe", "台湾青年", 6, 4, "年轻、潮流"),
    ("yunjhe", "台湾解说", 2, 0, "产品、赛事"),
    ("yunjhe", "台湾搞笑", 12, 6, "段子、整活"),
    ("yunjhe", "台湾低音", -12, -8, "夜话、情感"),
    ("yunjhe", "台湾播报", 8, 2, "资讯、公告"),
    ("ava", "国际女声", 0, 0, "多语言带货、跨境"),
    ("ava", "国际主播", 6, 2, "跨境直播、英文讲解"),
    ("emma", "英文女声", 0, 0, "英文口播、教程"),
    ("emma", "温柔英文", -8, -2, "英文陪伴、朗读"),
    ("andrew", "英文男声", 0, 0, "英文讲解、产品"),
    ("andrew", "磁性英文", -6, -6, "英文广告、旁白"),
    ("brian", "美式男声", 4, 2, "美式口播、播客"),
    ("brian", "轻松美音", 8, 4, "轻松、日常"),
    ("william", "澳式男声", 0, 0, "澳式英语、讲解"),
    ("william", "沉稳澳音", -6, -4, "正式、播报"),
    ("giuseppe", "意式男声", 0, 0, "意大利语、浪漫"),
    ("giuseppe", "低沉意音", -8, -8, "氛围、高客单"),
    ("hyunsu", "韩系男声", 0, 2, "韩风、护肤"),
    ("hyunsu", "韩语低音", -10, -6, "韩语旁白、夜话"),
    ("thalita", "葡语女声", 0, 2, "葡语、巴西市场"),
    ("thalita", "甜系葡音", 6, 6, "甜系、食品"),
    ("xiaoxiao", "播音腔女声", 4, -2, "正式、播报"),
    ("yunxi", "脱口秀", 16, 4, "脱口秀、段子"),
    ("yunjian", "口令教学", 8, 6, "口令、教学、跟练"),
    ("xiaoyi", "幼教老师", 0, 8, "幼教、绘本讲解"),
    ("yunyang", "新闻深度", -2, -2, "深度报道、专题"),
]

for _i, (_b, _n, _r, _p, _d) in enumerate(_VARIANTS, 1):
    _disp, _voice, _g, _loc = _BASE[_b]
    VOICES.append(dict(
        key=f"{_b}_x{_i:03d}",
        name=f"{_disp} · {_n}",
        voice=_voice,
        gender=_g,
        locale=_loc,
        rate=f"{_r:+d}%",
        pitch=f"{_p:+d}Hz",
        desc=_d,
        tags=_loc,
    ))

# ---------------------------------------------------------------- 分类
CATEGORIES = ["普通话·女", "普通话·男", "方言", "粤语", "台湾", "多语言"]


def category_of(v: dict) -> str:
    loc = v.get("locale", "")
    if loc == "普通话":
        return "普通话·女" if v.get("gender") == "女" else "普通话·男"
    return loc


def voices_by_category(cat: str | None = None) -> list[dict]:
    if not cat:
        return list(VOICES)
    return [v for v in VOICES if category_of(v) == cat]


VOICE_MAP: dict[str, dict] = {v["key"]: v for v in VOICES}

assert len(VOICES) >= 130, f"音色数量不足 130：{len(VOICES)}"


def get_voice(key: str) -> dict:
    return VOICE_MAP.get(key) or VOICES[0]


def _num(s, unit: str) -> int:
    try:
        return int(str(s).lower().replace(unit, "").replace("%", "").replace("+", "").strip())
    except Exception:
        return 0


def base_rate(key: str) -> int:
    """音色自带的语速百分比，如 -5"""
    v = VOICE_MAP.get(key)
    return _num(v["rate"], "%") if v else 0


def base_pitch(key: str) -> int:
    """音色自带的音调 Hz，如 -12"""
    v = VOICE_MAP.get(key)
    return _num(v["pitch"], "hz") if v else 0


def voice_names() -> list[str]:
    return [f"{v['name']}（{v['gender']}·{v['locale']}）" for v in VOICES]


def index_of(key: str) -> int:
    for i, v in enumerate(VOICES):
        if v["key"] == key:
            return i
    return 0
