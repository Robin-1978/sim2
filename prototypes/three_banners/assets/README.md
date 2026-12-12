# 《夜路三旗》首局 3D 素材

当前运行目录包含 82 个模型和 8 个音效。三套可拆卸的阵营车装保留可见的装货位。渡口灯标按实际路况切换号形，工地马架随施工显示，集镇货仓的灯为夜路标定入口。[车装与渡口同镜头对照](../../../docs/specs/three-banners/art/freight-daymarks.webp)

瓦房的垄瓦逐层相搭，正脊和山墙在檐口收翘。松林的枝叶逐层错开，入镇石路沿弯道错缝铺设。[集镇与渡口改前、改后](../../../docs/specs/three-banners/art/town-and-ferry.webp)

马帮的燕尾旗印奔马，石工社的方旗印石拱，灯会的尖旗印提灯。图案跟随旗面起伏，两面可见。渡口屋脊用双鲤托起朱日，集镇秤铺用红白布篷遮住果筐。

近景里，守备举燕纹漆盾，队长的红盔缨随落脚回弹。两位工人分别戴编笠和阵营色头巾，骡子两胁垂着菱纹鞍布。选中队伍按 **F** 跟随，向上滚动可近看采收、行军和过桥，按 **Home** 回到全图。[队伍与地标同机位对照](../../../docs/specs/three-banners/art/river-guild.webp)

制作路线为 **Blender 5.2.2 → GLB → Godot 4.7.2 3D**。素材是原创低多边形风格，首图使用固定斜俯视的正交镜头、可变的道路和 2D 状态界面。对象的运行值遵循 [RTS 对象状态接口](../../../docs/specs/three-banners/rts-state-contract.md)。

| 内容 | 位置 |
| --- | --- |
| 82 个运行模型 | [models/](models/)，包括三方营地、队伍、粮车和货物，以及北岭河谷、芦湾水乡、赤峡驿道、云岫茶关的建筑和地貌 |
| Blender 源文件 | [source/](source/)，`frontier_kit.blend` 为可编辑素材板，`grain_cart.blend` 为可编辑粮车；目录使用 `.gdignore` |
| 首图地表 | [草坡](textures/alpine_meadow.png)和[板岩](textures/alpine_slate.png)提供地表纹理。河流、北岭和松林沿战区向外围连续展开 |
| 8 条短音效 | [audio/](audio/)，覆盖车轮、施工、落闸、卸货、到货、拒绝通行、断粮和工程开通 |
| 模型 ID 与约定 | [catalog.json](catalog.json)，提供 GLB 路径、 Blender 源文件、接点及节点名称 |
| 首图坐标、道路与状态 | [frontier.json](map/frontier.json) 对应 GDD 的 8 个地点、9 条开局道路和 3 条工程道路，[preview_states.json](map/preview_states.json) 提供本地预览数据 |
| Godot 场景 | [game.tscn](../scenes/game.tscn) 连接本机 Python Platform，实时显示队伍和订单。[frontier.tscn](../scenes/frontier.tscn) 用于素材和状态预览 |

![Godot 河渡木闸桥与载粮驮车](../../../docs/specs/three-banners/art/ferry-gate.webp)

[当前河谷总览](../../../docs/specs/three-banners/art/valley-overview.webp) · [桥闸与烽台三态](../../../docs/specs/three-banners/art/landmark-states.webp) · [实际对局界面](../../../docs/specs/three-banners/art/ferry-orders.webp)

早期预览留有[烽台施工](preview/states.png)、[交付与木料报酬](preview/delivery.png)和[第二季会车台](preview/passing_bay.png)的操作画面。当前模型的各阶段可用文末的素材预览入口切换。

## 云岫茶关

水车渡的石路从西岸绕过竹林，云门烽口的山道从东侧通向茶市。弧形茶垄、竹丛和带晒匾的制茶作坊都能单独摆放，在地图 JSON 中可以调整位置、大小和朝向。茶田是地貌，运输订单仍交付粮食。[云岫茶关实机近景](../../../docs/specs/three-banners/art/tea-pass.webp)

## 素材工坊与跨地图复用

在选图页点「素材工坊」，或运行 `scripts/three-banners atelier`。「人物搭配」可切换职业，再单换头饰、左手、右手、背具、动作和布景。用「向左转」看挂点背面，「暂停动作」定格当前姿势。「地图素材」按地形、建筑、摆件与道路浏览模型。[工坊实景](../../../docs/specs/three-banners/art/field-atelier.webp)

| 组合 | 可拆部件 | 动作 | 已使用的地图 |
| --- | --- | --- | --- |
| 河岸渔人 | 竹笠、竹圈抄网、行囊、晾网架 | 探网、横扫、收回 | 芦湾水乡 |
| 山场石匠 | 包头巾、右手木槌、左手石錾、石台 | 扶錾、举槌、落槌 | 赤峡驿道 |
| 巡夜提灯人 | 巡夜帽、提梁风灯、行囊、灯架 | 举灯、左右巡望、收手 | 北岭河谷 |

**给新地图放一个人物。** 在工坊试好搭配，点「复制搭配 JSON」，用一个新名字存入 [field_library.json](map/field_library.json) 的 `roles`。在地图 JSON 的 `workshops` 中引用它。下例的 `at` 是 Godot 地面 X、Z 坐标，`yaw` 是绕竖轴的角度。地图负责落地，场景人物随游戏暂停，不占调兵编制。

```json
"workshops": [{"role": "net_mender", "at": [-21.6, -3.9], "yaw": -28}]
```

**扩展部件或动作。** 通用人物 `kit/artisan` 的头饰原点在头部关节，手具原点在掌心，背具原点在上背。制作新件时沿用 [field_models.py](../tools/field_models.py) 的米制尺寸与挂点，在 `FIELD_MODELS` 登记并运行 `scripts/three-banners assets`，工坊会按挂点列出新件。布景的本地位置和朝向取自 `stations`。动作使用 `actions` 里的秒数、从 0 至 1 的节拍和关节局部欧拉角（Godot XYZ 分量，单位为度），每个关节按节拍给一组姿势，第一帧与末帧相同即可循环。三个预设使用同一底模，各自的工具与动作可以独立替换。

## 模型挂点

- 芦湾的横舟托起桥面，架空粮栈带装卸梯，浅滩的香蒲生在低岸。赤峡的券石拱跨越沟底，驿站有遮阳廊和登顶木梯，外围用分层丹崖标记峡壁。两座区域桥的通行方向沿 Godot 局部 Z 轴。`BarrierPivot` 绕局部 Z 轴在 0° 落闸、78° 抬闸。
- 粮车包含 `BannerSocket`、两个 `CargoSlot`、独立轮轴和挂接驮骡的 `HitchSocket`。车轮转角与蹄步由实际显示行程推进，驮骡的头、尾和四蹄独立摆动。货位按确认件数挂粮袋或木捆。授权视图确认装卸工时后，`FreightHandler` 在停靠位等待车厢就位，再做双手搬运姿势。
- 粮车轮毂有铜衬和铁箍，车栏有镶纹、包铁及尾板铰链。粮袋用缝线和仓封辨认，木捆可从两端看到年轮与绳结。`MuleTasselLeft` 和 `MuleTasselRight` 随原步态摆动，工队围裙跟着走路和作业轻摆，守备肩甲跟随原肩关节。
- 工队两人、守备三人，每人的胸、头、双髋、双膝、双脚、双肩与双肘独立挂接。支撑脚记住落点，髋膝跟随地表，起落脚平缓加减速。队伍从站位并入道路，原地转向时也会迈步。换路时躯干、鞋底和蹄子共同过渡到新路面。割粮用镰刀，伐木用斧，施工用木槌。守备稳定持矛，披肩随步摆动。暂停固定已显示的位置、朝向和关节，恢复后从该帧继续。朱红燕尾、靛蓝折角、金黄三角分别代表马帮、石工社和灯会。
- 公用账仓由 `logistics_post` 的遮棚、木台和账桌组成。`DepotWorks` 包含前哨挡板、踏台和仓楣，按建设结果挂接。四个 `StockSlot` 展示实物，`PostBannerSocket` 展示控制方。粮田 `Crops` 可独立显隐。
- 河渡 `BarrierPivot` 绕 Godot 本地 Z 轴转动，0° 关闭、78° 打开。烽台废墟、施工和修复模型共用同一地面原点。脊地会车台有两个停靠点。
- 道路模块边长 6，路面宽 3.4。目录中的接点使用 Godot 局部 XYZ 坐标。坡道和坡地边长一致，高端同为 0.9。源文件用 Blender 的 Z 向上，导出转换成 Godot 的 Y 向上。

## 首图地形和材质

河谷西岸和东坡有连续的板岩山脊。河湾水车通过独立轴挂点转动，石径连接渡棚和磨坊。马帮营后侧是篷布货廊和系骡栏，石工营的吊架和短轨道接到高低两层的采石坡，灯会梯田由引水亭、贴坡水渠和砌石田埂串联。道路材质加入双车辙、碎石路肩和东坡石路纹理。集镇从货场经北巷门、台阶和两层街区通往钟楼。

首图依据 GDD 的 8 个指挥地点与 12 条战略道路布置。坡巷、货廊和田渠用于呈现各地作业。地图界面从同一份地形制作等高线和河道，以对局的可见队伍和路况绘制标记。预览和实局共用地形、材质和模型。道路通车、队伍任务、库存和工程状态来自 Platform。

`textures/alpine_meadow.png` 由内置 ImageGen 生成，供 [地表材质](../scenes/meadow.gdshader) 使用。制作提示词如下。

> Use case: stylized-concept. Asset type: tileable diffuse ground texture for an original isometric 3D mountain trading settlement game. Generate one square seamlessly repeating terrain swatch seen directly overhead, filled edge to edge. Fine brushwork of humid alpine meadow and pine forest floor, subtle intermingled olive and moss green grasses, quiet warm earthy sage, an occasional tiny dry ochre twig or gray pebble, small organic patches with soft transitions. Muted medium values and low contrast, fine grain at miniature scale, matte traditional painted miniature diorama look. Uniform overcast illumination without shadows, occlusion, highlights, or lighting direction. Organic even distribution, no central composition, visually compatible across opposite edges for tiling. No landmarks, trees, roads, large pattern, perspective, map symbols, letters, borders, frames, or water.

`textures/alpine_slate.png` 由内置 ImageGen 生成。岩壁沿坡面混合三个方向的纹理，土路用同一纹理呈现碎石变化。制作提示词如下。

> Use case: stylized-concept. Asset type: repeating diffuse albedo swatch for exposed mountain rock in an original hand-painted isometric 3D strategy game. Fill a square edge-to-edge with fine striations of grey-green alpine slate, broad subdued veins of charcoal grey and muted ochre, gentle variations of cool limestone grey. Rock strata have predominantly diagonal fine grain at about 20 degrees and a few weathered soft cracks. Painted surface with medium-low contrast and fine brush strokes. Flat, front-on orthographic projection of the surface with directionless lighting and no ambient shadows; edges should tile without a visible discontinuity. No trees, plants, water, scenery, depth, obvious major cracks, repeating objects, lettering, borders, shiny reflections, or perspective.

## 运行和校验

从仓库根目录使用统一入口。Godot 和 Blender 都在本机按需启动，项目使用系统中文字体。素材预览可用空格切换状态、Tab 切换车辆。

```sh
scripts/three-banners doctor
scripts/three-banners play
scripts/three-banners preview
scripts/three-banners check
scripts/three-banners check-live --movement
```

在实局选中一支队伍后按 `F` 可放大跟随。用 `Home` 回到全图，点击左侧小地图可跳转查看渡口、工程或队伍。

默认从 `/ssd/godot-4.7.2/` 读取 Godot，从 `/ssd/blender-5.2.2-linux-x64/` 读取 Blender。其他工作站可用 `THREE_BANNERS_GODOT` 和 `THREE_BANNERS_BLENDER` 指定可执行文件。下列命令用 Blender 后台重建 GLB 和 WAV，并重新导入 Godot。

```sh
scripts/three-banners assets
```

默认对局启动本机服务并管理桌面存档。也可启动指定存档的独立服务，再让 Godot 连接。远程模型通过现有 `~/.sim2/llm.json` 与交互 Bash 加载凭据。

```sh
scripts/three-banners serve --db /tmp/night-roads.sqlite --provider remote
scripts/three-banners play --server http://127.0.0.1:8788/api/v1/rts
```

## 河谷日照与指挥界面

[同机位日景，上图为调整前，下图为调整后](../../../docs/specs/three-banners/art/river-light-comparison.webp) · [渡口暮色](../../../docs/specs/three-banners/art/river-dusk.webp) · [云岫运粮实窗](../../../docs/specs/three-banners/art/tea-pass-delivery.webp)

三维场景对照使用 Godot 预览关卡的同一座渡口。太阳投影随季节进度拉长，集镇和渡口的灯在后段亮起。正交相机的深度图用于增强屋檐、车轮和草地相接处的明暗，旗面与云影共用风的时钟。地图上的车标及箭头由本方视图生成，箭头只覆盖当前已经进入的路段。任务、货物、阵营和是否断粮仍由实际对局决定。

菜单及载入页的山形由 [ink_hills.gdshader](../scenes/ink_hills.gdshader) 绘制。队伍栏使用本次通过 ImageGen 生成的[工队、守备、粮车图集](../art/companies.webp)，每格 128 × 128。三个图标用于辨认职业。场景中的模型、道路、阴影和水面由 Godot 实时绘制。桌面打包脚本从项目的 art 目录一并复制图集和地图卡。
