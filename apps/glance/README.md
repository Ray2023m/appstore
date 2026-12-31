# Glance

自托管仪表板，聚合 RSS、天气、书签、监控等信息源，配置全部写在 YAML 文件里。

## 与官方包的区别

官方 1Panel 包只挂载单个 `data/glance.yml` 文件，没有 assets 目录，配置里写 `assets-path` 会报 `assets directory does not exist`，自定义 CSS 也无处放；拆分的配置文件（`$include`）同样用不了。

本包把整个目录挂载在应用目录的 `data/` 下，更新不丢失：

- `data/config/` → 容器 `/app/config`，主配置 `glance.yml`，可拆分多个文件用 `$include` 引用
- `data/assets/` → 容器 `/app/assets`，自定义 CSS、图标、logo 放这里，通过 `/assets/` 路径访问

默认配置已写好 `server.assets-path: /app/assets` 和 `theme.custom-css-file: /assets/user.css`，改 `data/assets/user.css` 即可加自己的样式。

## 使用

安装时设置网页端口，浏览器打开 `http://服务器IP:8080`。

改配置直接编辑应用目录下的 `data/config/glance.yml`，保存后自动重载，无需重启容器。配置写法见[官方文档](https://github.com/glanceapp/glance/blob/main/docs/configuration.md)。

## 从官方包迁移

1. 备份旧应用目录下的 `data/glance.yml`
2. 卸载官方包，安装本包（端口填原来的）
3. 把备份的 `glance.yml` 覆盖到新应用目录的 `data/config/glance.yml`
4. 自定义 CSS 放到 `data/assets/`，并确认 `glance.yml` 里 `custom-css-file` 指向的文件名一致
5. 重启容器，日志不再报 assets 目录不存在即迁移完成
