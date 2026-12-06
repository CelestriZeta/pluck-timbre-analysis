# CCMusic 来源核对证据

这些文件从原临时目录保留，不参与P001特征拟合。

- `ccmusic_asr.json`：旧示范WAV口播序号的离线识别输出。原临时工具为Vosk 0.3.45及small-cn-0.22模型；识别结果是辅助证据，原WAV保留在 `data/evaluation/`。可重新下载的模型、重采样音频和下载ZIP已清理。
- `stimulus_identity_matches.json`：完整版本第34／35条声音与CTIS候选源录音的相关匹配结果，属于对应关系核对，不能据此确认全部37条原评分刺激的身份。
- `instrument_timbre_tree.json`：当时保存的上游仓库文件清单快照。固定数据版本与指纹仍以数据目录及分析元数据为准。

身份匹配检查的入口为 `python scripts/audit_ccmusic_identity.py`，在项目根目录运行。其结果与所有跨版本评分限制一起解释，详见上级目录的研究结果说明。
