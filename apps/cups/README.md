# CUPS 打印服务

Docker 版 CUPS 网络打印服务（ydkn/cups），网页端口 631，管理员账号 admin，密码安装时设置。

添加 WiFi 打印机：打开 http://服务器IP:631 → Administration → Add Printer，选网络打印机或填 IPP 地址（如 ipp://打印机IP/ipp/print），选对应驱动或 Generic IPP Everywhere。

配合反向代理加账号鉴权后，可远程提交打印任务。配置持久化在 data 目录。
