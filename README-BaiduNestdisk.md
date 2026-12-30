目前百度领券一直错误
⚠️ 异常状态码: 110500, 信息: {'errorNo': 110500, 'message': '活动不存在', 'result': [], 'logid': '2236495808'}

10分钟60秒下载券
https://wan.baidu.com/gameapi?action=bonus_task_game_play_report&gameId=120690595&taskId=373&activityId=76&isFirstReport=0

40分钟5分钟下载券
https://wan.baidu.com/gameapi?action=bonus_pan_task_list&channel=10051

# 相应类型
https://wan.baidu.com/gameapi?gameId=121549018&channel=10051&taskType=30&taskId=374&activityId=76&needTaskIds=&action=bonus_game_tasks

从响应看，有三种任务：
taskId=373：在线奖励，需连续在线 2400 秒（40 分钟），奖励 5 分钟下载券。remainingTaskTime: 2400
taskId=374：今日累充 5 元，eachTaskNeedPayAmount: 5
taskId=376：累计充值 60 元送 30 天 SVIP，eachTaskNeedPayAmount: 60
其中只有任务 373 是可以通过挂机上报完成的，374/376 需要实际充值，脚本没法自动完成。

似乎靠这个判断你是否在线，已经添加
https://wan.baidu.com/gameapi?channel=10051&activityId=76&action=bonus_game_rewards

# 新bug
AI：https://chat.deepseek.com/a/chat/s/9fbd7e25-ea0b-433b-820e-a792e7fd1cac
❌ 严重错误：Cookie 已失效/未登录！
这个也可以重新尝试

# 准备新增一个公益站每日签到 TODO
https://agentrouter.org/console/topup

# 签到因为CF的原因挂了
https://chat.deepseek.com/a/chat/s/d1312ff2-fbd6-446d-954e-73d367c82507
密码登录功能被删干净了