# 镜中取月 v0.4.10 · Windows 试用版

基于 Mediapipe 相关功能模块制作的AR魔法交互程序。

冰阵锁定小幅抖动，按照肩部朝向转动。掌心释放有折射与冲击波的冰晶风雪。伸掌挡住肘部时，结合掌向、肩腕位置和前伸信息估算强度，无法直接测量被遮住的肘角。镜界保留分层折射和水纹，去掉月亮。单手水球平滑跟随，短时丢掌可用可信的手腕位移衔接。水火均握拳后摊开召唤。手部遮挡使用当帧关键点估算，交叠处可能漏边。兼容画质保留简化显示。

手部和姿态模型同时处理同一帧。取消校准恢复原状态，切换输入清空旧画面。水球发射后，提示区显示冷却和摊手时限。发射时握着的拳头需要先松开，再重新握拳、摊开。

## 直接运行

试用包完整解压后双击「启动摄像头.cmd」，窗口标题应为 v0.4.10。也可以双击「构造动作演示.cmd」离线预览，无需摄像头。

旧版回退可下载[v0.4.4 Windows 运行包](https://github.com/hsbslscswda/Python-/releases/download/v0.4.4/MirrorMoon-Windows-v0.4.4.zip)，完整解压后双击「启动摄像头.cmd」。无需安装Python；保留_internal。旧版标题为 v0.4.4。C关闭摄像头，Esc重置，空格暂停，F11全屏。所有功能本机运行，不依赖LLM或网络服务。

## 坐着也能操作

- 冰魔法：一手抬到胸/颈前握拳或横臂召唤，另一手开掌前伸，从掌心释放冷雾与冰晶；伸臂增强。副手搭腕/前臂，或在施法手旁同时开掌共鸣，可过载。施法手握拳停法留阵，放下收阵；腿/桌面低位不召唤。
- 镜界术：双手靠近停顿再拉开，平移/缩放/旋转；慢合保持收镜、快合碎镜。大开合一上一下/一左一右出画保持；双臂自然放下持续 0.30 秒后直接收镜，手腕可在画内。单纯遮挡/追踪丢失保持，不能缺手触发碎镜。
- 水球术：握拳后摊开，水球浮在掌上。双掌张开后取中点，拉开变大，靠拢缩小。短时丢手保持约 0.22 秒，移开一手后跟随留下的手。单手摊开瞄准，再握紧 0.45 秒发射，提前松开取消。掌心正对镜头时飞向画面中心，斜掌调节落点。取消搭腕发射。冷却 0.65 秒后重新握拳摊开召唤。拍掌或双臂下垂出画 0.30 秒结束。深度与碰撞均为单目估计。
- 掌心火焰：握拳后在 2.2 秒内摊开点火，双手独立。半握缩小，握紧或翻掌向下熄灭。再次点火需握拳后摊开。

手动切换免垂手；切换/重置/关闭摄像头清理状态。月刃和雷霆UI隐藏，内部索引保留供兼容测试。点“记录日志”开始/停止，不保存个人影像、不上传；反馈动作/现象和大致时间，Codex自行提取本机诊断。坐姿与视觉质量待真人复测。

## 开发者

Python3.12 x64，依赖锁在requirements-lock.txt。准备环境后：

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements-lock.txt
uv pip install --python .venv/Scripts/python.exe -e . --no-deps
.venv/Scripts/python.exe tools/prepare_models.py
.venv/Scripts/python.exe -m mirror_moon --autostart --diagnostics
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/ruff.exe check src tests tools
.venv/Scripts/python.exe tools/graphics_smoke.py
.venv/Scripts/python.exe tools/spell_smoke.py
.venv/Scripts/python.exe tools/spell_smoke.py --compat --output local/new-spells-compat
.venv/Scripts/python.exe tools/shader_probe.py
.venv/Scripts/python.exe tools/ui_smoke.py
.venv/Scripts/python.exe tools/build.py
.venv/Scripts/python.exe tools/package_smoke.py --app-dir '实际打包目录'
.venv/Scripts/python.exe tools/zip_smoke.py --app-dir '实际打包目录'
```

`--demo --mode water/fire`是构造输入，不是真人识别；`--video 路径`是明确标注的视频回放。最新[验证记录](docs/VALIDATION.md)区分软件、原生连通、构造输入和待真人项。[交接说明](docs/HANDOFF.md)给最短自测。精确5cm、真实深度/碰触、精确人体遮挡与完整流体仿真不作虚假承诺。D、最终课程报告、真实分工、教师模板和真人视频尚未完成。
