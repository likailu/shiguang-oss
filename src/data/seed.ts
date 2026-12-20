import type { Snapshot, Entry, Category } from './types.ts'
import { day, clock, uid } from './utils.ts'
const base = [
  ['日常生活', 'home', '#338971', '#6ec1a8'],
  ['财务消费', 'wallet', '#bd7837', '#f4b675'],
  ['工作记录', 'work', '#4a7ec3', '#90b4fa'],
  ['知识积累', 'book', '#8962bc', '#c09de9'],
  ['健康运动', 'run', '#29888a', '#6fc8cf'],
  ['个人档案', 'folder', '#607499', '#a2b6d5'],
  ['人际关系', 'people', '#c4617b', '#ed9bb3'],
  ['人生记录', 'pin', '#a48637', '#e2c479'],
]
// Fictional sample records only. No attachments or contact numbers.
const seed: [number, number, string, string, number?, number?, number?, string?][] = [
  [0, 4, '湖畔绿道晨跑', '沿江跑了 5.2 公里，用时 31 分钟，平均配速 5′58″。', 0, 5.2, 0, 'run'],
  [
    0,
    3,
    '《云湾漫游记》读书笔记',
    '主人公在旧灯塔里找到一本航海日记，决定沿着手绘地图旅行。',
    0,
    0,
    1,
  ],
  [1, 1, '周末采购清单', '超市补货，买了燕麦、牛奶、咖啡豆和水果，合计 238.60 元。', 238.6],
  [1, 2, '产品迭代周会', '优先优化全局搜索，批量导入延后两周，等数据去重方案确认后再上线。', 0, 0, 1],
  [
    2,
    0,
    '书房空调维修',
    '云师傅上门更换了电容。原报价 260 元，实付 220 元。',
    220,
    0,
    0,
    'repair',
  ],
  [
    2,
    6,
    '小禾推荐的湖边民宿',
    '星湖边的「云朵小屋」，可以带狗入住。小禾说二楼东向房间能看日出。',
    0,
    0,
    1,
  ],
  [3, 1, '和阿栗喝咖啡', '两杯拿铁，实付 56 元。聊了下个月去云湾的行程。', 56, 0, 0, 'coffee'],
  [3, 4, '公园夜跑', '晚饭后绕公园两圈，跑了 4.8 公里，用时 30 分钟。', 0, 4.8],
  [4, 7, '云湾旅行计划', '周末去云湾看灯塔，沿海岸线骑行半天。'],
  [5, 2, '搜索体验设计评审', '搜索结果需要保留原始来源，支持通过时间、人物和分类缩小范围。'],
  [5, 4, '周末长跑', '河畔慢跑 8 公里，用时 54 分钟，回来后拉伸了 10 分钟。', 0, 8],
  [6, 1, '地铁交通卡充值', '通勤卡充值 100 元。', 100],
  [7, 5, '借书卡到期日', '星河图书馆的借书卡在 2032 年 6 月到期，可在线续期。', 0, 0, 1],
  [
    8,
    3,
    '个人知识库搭建思路',
    '收集时减少手动分类，使用时用关键词、时间和人物找回，保留每条信息的出处。',
  ],
  [9, 0, '客厅打印机耗材', '打印机使用 805 黑色和 805 彩色墨盒，备用的放在书柜下层。'],
  [10, 4, '傍晚轻松跑', '轻松跑完 3 公里，沿途遇到了小雨。', 0, 3],
  [11, 1, '音乐会员续费', '音乐会员年费 168 元，已关闭自动续费。', 168],
  [16, 7, '星湖周末散步', '沿着栈道走到星湖公园，拍了几张落日。'],
  [17, 3, '阅读时的专注练习', '读完一小节，合上书，用三句话概括刚才读到的内容。'],
  [20, 1, '云盘会员续费', '云盘包月订阅 25 元。', 25],
  [24, 5, '笔记本电脑购买凭证', '云杉笔记本购于示例商城，可在订单页下载电子发票。'],
  [26, 6, '阿栗的咖啡偏好', '喜欢浅烘、花果香，不加糖。下次见面带一包埃塞俄比亚豆子。'],
  [40, 0, '书房空调清洗', '拆洗滤网，清理出风口。上门费用 80 元。', 80],
  [47, 2, '项目启动会', '个人资料搜索项目正式启动，首期聚焦快速记录与检索。'],
]
const fieldSets = [
  ['物品', '位置'],
  ['商家', '支付方式'],
  ['项目', '参与人'],
  ['作者', '来源链接'],
  ['运动类型', '用时（分钟）'],
  ['存放位置', '到期日'],
  ['人物', '联系方式'],
  ['地点'],
]
const tags = [
  ['跑步', '湖畔'],
  ['读书'],
  ['购物'],
  ['产品', '会议'],
  ['空调', '维修'],
  ['旅行', '小禾'],
  ['咖啡'],
  ['跑步'],
  ['旅行'],
  ['产品'],
  ['跑步'],
  ['通勤'],
  ['借书卡'],
  ['笔记'],
  ['打印机'],
  ['跑步'],
  ['订阅'],
  ['旅行'],
  ['读书'],
  ['订阅'],
  ['电脑'],
  ['咖啡'],
  ['空调'],
  ['产品'],
]
export function demo(): Snapshot {
  const categories: Category[] = base.map(([name, icon, color, dark], i) => ({
    id: icon,
    name,
    color,
    dark,
    icon,
    fields: fieldSets[i],
  }))
  const now = new Date()
  const entries = seed.map(([n, c, title, text, cost, km, fav, icon], i): Entry => {
    const at = new Date(Math.max(new Date(day() + 'T00:00').getTime(), now.getTime() - (i + 1) * 60000))
    const date = day(n)
    const time = n ? ['18:20', '11:32', '19:46', '09:30'][i % 4] : clock(at)
    const createdAt = new Date(date + 'T' + time).toISOString()
    return {
      id: uid(),
      categoryId: categories[c].id,
      title,
      text,
      date,
      time,
      icon,
      favorite: !!fav,
      files: [],
      source: '示例',
      createdAt,
      updatedAt: createdAt,
      cost: cost || null,
      km: km || null,
      tags: tags[i],
      metadata: km
        ? { 运动类型: '跑步' }
        : icon === 'repair'
          ? { 联系方式: '示例联系人，未提供号码' }
          : {},
    }
  })
  return {
    version: 1,
    revision: 0,
    categories,
    entries,
    tags: [...new Set(tags.flat())],
    prefs: {
      name: '拾光用户',
      compact: false,
      art: true,
      theme: 'system',
      suggestions: true,
      confirmClassification: true,
      model: '',
      endpoint: '',
    },
    chats: ['近 30 天花了多少？', '小禾推荐的民宿', '最近的读书笔记'].map((text, i) => ({
      id: uid(),
      sample: true,
      questions: [{ text, at: new Date(now.getTime() - (i + 1) * 3600000).toISOString() }],
    })),
  }
}
