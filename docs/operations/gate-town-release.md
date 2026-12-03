# 门下小镇发布与角色恢复

门下小镇采用单实例单玩家的存档模型。托管时，每位玩家使用独立的运行目录、数据库和服务进程。将服务绑定到回环地址，在接入层终止 HTTPS 并按已登录账号将请求路由到自己的实例。接入层须覆盖页面、API 和事件流，转发原始 Host，关闭事件流缓冲，并将服务变量 `SIM2_PUBLIC_ORIGIN` 设置为玩家实际使用的 HTTPS 源（例如 `https://town.example.org`）。浏览器的写操作按协议、主机及端口核对来源。管理入口和管理凭证仅向存档管理员开放。

## 构建与验证

从发布提交构建 wheel。发布脚本使用 Git 归档，在临时目录构建，并逐文件比对内置世界的内容。记录输出的提交号和包摘要。

```bash
python scripts/build_release.py --revision HEAD --output dist
sha256sum dist/*.whl
```

从同一发布提交运行通用 God 探针和试烧场景。后者每轮新建一个存档、提交试烧委托，检查 Director 立项、唐真执行、平台结案、个人经验落库和章节引用完工事件。保留通过轮数和各角色的实际 token 用量。

```bash
python scripts/verify_agent_models.py --provider remote --skip-local
python scripts/verify_gate_town_agents.py --provider remote --runs 3
```

在目标虚拟环境安装该 wheel 后，用安装包自带的世界创建新实例。

```bash
python -m pip install dist/sim2-0.2.0-py3-none-any.whl
sim2 init --world gate_town --instance-id gate-town --runtime-root /srv/sim2/player1
sim2 serve --host 127.0.0.1 --port 8080 --runtime-root /srv/sim2/player1 --instance-id gate-town
```

用服务管理器提供专属运行账号、可写的存档目录、管理员令牌和模型配置所引用的环境变量。进程重启后检查同一存档能继续、事件流能更新、普通账号无法访问其他实例。将备份恢复到隔离目录验证后再替换生产存档。升级现有世界前，停止实例并备份整个运行目录；使用同一提交的 `scripts/upgrade_instance.py` 更新副本，确认人物、在途订单、库存和上次玩家操作后再切换。

## 玩家凭证

浏览器在首次建角请求前为该实例保存随机恢复凭据。首次响应丢失时，可在原浏览器刷新入口，点击已有角色继续。成功后服务返回短期会话和长期恢复凭证。浏览器按实例和角色保存恢复凭证，数据库只存摘要。原浏览器可跨服务重启续玩。清空浏览器数据、更换设备或迁移尚无凭证的旧存档后，由拥有管理权限的人在正确实例恢复角色，重新签发凭证。恢复凭证和管理员链接均属于私密信息。

## 手动等待恢复

每个实例保留最近 200 个等待任务的状态。重新打开存档时，服务用已经提交的世界分钟核对未完成任务，记录已推进和剩余时长。原浏览器再次选择同一种等待，可以继续剩余时长。服务恢复后保留玩家是否继续等待的选择。

## 邀请试玩的记录

每个试玩账号单独记录首次十分钟的选择、次日是否主动找回同一居民、玩家自己如何描述昨天与今天的因果。按真实活跃时长汇总供应商账单费用，单独列出无人在线时运行世界的费用。浏览器端分别计时从提交交易到看见成交回执、从重新连接到显示正确世界状态，记录成功次数、失败次数和耗时分位数。样本量随报告列出。

## 玩法验收

新档中追踪居民的钱包、实际领薪工序、买不起食水的时段，以及货物是否被使用。闻鹭在诊所需要布时能送货领薪，石湾缺布后能织布再收工钱。缺少一餐两水预算的五名居民可在本职无可做工作时接有预算、耗原料的采收或采薪工作。水庭工人缺工作餐时先领饭，再开工。

苏陶在玩家面对面问及余水时，根据随身余量和玩家本人留下的旧约回执答复。她保留自用的一份。报价出现在交易列表，玩家接受后才交换货物和钱。面向真人的首次十分钟与隔日回访沿用《苏陶的旧约》的观察口径。

### Nginx 单玩家入口

仓库的 `deploy/gate-town.nginx.conf.template` 为每个玩家域名生成一个独立的 HTTPS 虚拟主机。先在内网创建实例，备好该域名的证书、私钥和专属密码文件；使用 `htpasswd -cB /etc/nginx/town-player1.users player1` 交互设置首个账号。将下列命令的变量换成实际部署值，在 Nginx 的配置目录渲染并检验配置，再按现网流程加载。

```bash
export TOWN_HOST=town.example.org TOWN_LISTEN=443 TOWN_PORT=8080
export TOWN_CERT=/etc/nginx/tls/town.crt TOWN_KEY=/etc/nginx/tls/town.key
export TOWN_USERS=/etc/nginx/town-player1.users
envsubst '${TOWN_HOST} ${TOWN_LISTEN} ${TOWN_PORT} ${TOWN_CERT} ${TOWN_KEY} ${TOWN_USERS}' \
  < deploy/gate-town.nginx.conf.template > /etc/nginx/conf.d/town-player1.conf
nginx -t
```

给后端进程设置 `SIM2_PUBLIC_ORIGIN=https://town.example.org`。玩家使用 TLS 和自己的网关账号登录，游戏会话通过单独的请求头传递。网关在转发前去掉入口密码，事件流关闭代理缓冲。创建实例、切换实例、编辑世界、运行时控制及管理页面通过内网管理通道访问。每位玩家须分配独立的密码文件及后端端口。[Nginx 代理模块](https://nginx.org/en/docs/http/ngx_http_proxy_module.html) · [Nginx HTTP 身份验证](https://nginx.org/en/docs/http/ngx_http_auth_basic_module.html)
