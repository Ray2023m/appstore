# Transmission Web Control Next

Transmission 浏览器管理界面，采用 Transmission 新 RPC 协议（JSON-RPC 2.0 + snake_case，Transmission ≥ 4.1.0）重写。

## 来源与致谢（重要）

- 本项目的**界面布局与功能设计参考** [ronggang/transmission-web-control](https://github.com/ronggang/transmission-web-control)（作者：栽培者，该项目已于 2025-06-01 归档停更，MIT 许可证）。
- 本项目是**独立重写实现**：前端原生 JS、通信层原生 JSON-RPC 2.0，未复用原项目 jQuery/EasyUI 代码；**不是原项目的官方续作**，与原作者无隶属关系。
- 保留 MIT 许可证及原作者版权声明（见 [LICENSE](LICENSE)）。
- RPC 协议依据 Transmission 官方规范：https://github.com/transmission/transmission/blob/main/docs/rpc-spec.md

## 与原项目的区别

| | 原项目 1.6.1 | 本项目 |
|---|---|---|
| RPC 协议 | 旧协议（arguments/tag、kebab-case） | JSON-RPC 2.0 + snake_case |
| 前端 | jQuery + EasyUI | 原生 JS |
| 适用 Transmission | 2.94 时代 | ≥ 4.1.0（基于 4.1.5） |

保留的显示口径：分享率 3 位小数、哨兵 -1 显示 `-`、-2 显示 `∞`；0 字节显示 `0 B`；时间戳 0 显示 `-`；Tracker 警告与 error_string 同文去重；左侧计数为 0 也显示；配置保存不写空目录值。

已知取舍：中文界面、无主题切换、无插件、无移动端专用页；Tracker 增删改未做（新规范 tracker_add 等已弃用、推荐 tracker_list）。

## Docker

镜像基于 `lscr.io/linuxserver/transmission:4.1.5`，内置本 UI（TRANSMISSION_WEB_HOME）。

```bash
docker compose up -d --build
# 打开 http://<机器IP>:9091/transmission/web/
```

或使用预构建镜像（GitHub Actions 构建推送 ghcr）：

```
ghcr.io/ray2023m/transmission-web-control-next:1.0.0
```

## 1Panel 应用商店

已收录于 [Ray2023m/appstore](https://github.com/Ray2023m/appstore) 的 `apps/transmission-web-control-next`，在 1Panel 第三方商店同步后安装。

## 本地验证

```bash
node test/test.js   # mock 新协议 RPC，19 项断言
```

## 许可证

MIT，见 [LICENSE](LICENSE)（含原作者版权声明）。
