# 崩坏3一条龙 0.7.3 · Windows x64 增量更新

[下载 0.7.2 → 0.7.3 增量包](https://github.com/wxc4234/BH3-OneDragon/raw/refs/heads/downloads-v0.7.3/BH3-OneDragon-0.7.2-to-0.7.3-Windows-x64.zip) · 4.91 MiB · [校验文件](SHA256SUMS.txt)

仅适用于已有的 0.7.2 完整目录。首次安装请看[源码安装说明](https://github.com/wxc4234/BH3-OneDragon/tree/86654cf7117d7d12988b56f09ad53e657d52389f#从源码启动)。这是第三方工具，使用自动操作有账号风险。

1. 退出助手，备份原文件夹中的 `data`。
2. 在下载目录运行 `Get-FileHash .\BH3-OneDragon-0.7.2-to-0.7.3-Windows-x64.zip -Algorithm SHA256`，对照下方摘要。
3. 将压缩包里的「崩坏3一条龙」文件夹与原目录合并，替换同名文件。保留其余文件，尤其是原 `_internal` 和 `data`。无需重新固定开始菜单。
4. 正常启动助手并在「游戏设置」运行离线自检。程序请求管理员权限时由 Windows 显示 UAC。

```text
bcb5a3d6b3c67eb4edfeea4cea9f8663a9a6ff56853aae1274c86475056b1dba
```

本次更新覆盖深层序列回中和绕场找门、最终真我门、孑遗千星战斗、滚动比较刻印、购买及升级。版本验证和限制见[完整更新说明](https://github.com/wxc4234/BH3-OneDragon/blob/86654cf7117d7d12988b56f09ad53e657d52389f/docs/更新说明.md)。

本项目原创部分适用 [MIT + NO CLAUDE（MITNC-1.0）](https://github.com/wxc4234/BH3-OneDragon/blob/86654cf7117d7d12988b56f09ad53e657d52389f/LICENSE)，第三方组件的许可见原发行目录。增量包不含个人设置、日志、游戏截图或可选传送门模型。
