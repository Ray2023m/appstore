# Authelia

自托管单点登录与双因素认证门户，支持 OpenID Connect（OIDC）。本包预置了一个名为 Atrium 的 OIDC 客户端，用于给 Homepage 开启 OIDC 登录。

## 产品介绍

Authelia 是开源的认证与授权服务器：一个账号加双因素（TOTP 动态码 / WebAuthn 通行密钥），就能给家里多个服务统一登录。没有注册入口，用户名单完全由管理员控制。

## 安装表单说明

| 字段 | 说明 |
| --- | --- |
| 端口 | 容器 9091 映射到宿主机的端口，反代指向它 |
| Authelia 访问域名 | 浏览器访问 Authelia 的域名，可带端口，不要写 `https://`，如 `auth.example.com` 或 `auth.example.com:9443` |
| Cookie 域名 | 根域名，如 `example.com`；Authelia 与被保护服务必须在同一根域名下 |
| 管理员用户名 / 密码 / 邮箱 | 唯一的管理员账号，密码请妥善保存 |
| Homepage OIDC 回调地址 | 完整 URL，格式 `https://<Homepage 域名>/api/auth/callback/homepage-oidc`，端口要和浏览器实际访问的一致 |
| OIDC Client ID | 默认 `atrium`，填进 Homepage 时保持一致 |
| OIDC Client Secret | 安装时可点随机生成；把同一个值填进 Homepage，见下 |

## 安装后步骤

1. **反向代理**：给 Authelia 访问域名建一条 HTTPS 反代，指向本机安装端口。Authelia 的 Cookie 是 Secure 的，必须走 HTTPS 才能登录；反代需透传 `Host`、`X-Forwarded-Proto`、`X-Forwarded-For`。
2. **首次登录绑二步验证**：浏览器打开 `https://<Authelia 访问域名>`，用管理员账号登录，按提示绑定 TOTP（手机验证器 App 扫码）或通行密钥。本包的 OIDC 客户端默认要求双因素（`authorization_policy: two_factor`），没绑二步验证会被拦在登录流程里；确实不想要二步验证的，把数据目录 `configuration.yml` 里的 `two_factor` 改成 `one_factor` 并重启容器（注意：表单字段变更重建容器时配置会按表单重新生成，手改内容会被覆盖，改之前先想清楚）。
3. **Homepage 开 OIDC**：给 Homepage 容器加环境变量后重建：

   ```text
   HOMEPAGE_AUTH_ENABLED=true
   HOMEPAGE_AUTH_SECRET=<至少 32 位随机字符串>
   HOMEPAGE_EXTERNAL_URL=https://<Homepage 域名>
   HOMEPAGE_OIDC_ISSUER=https://<Authelia 访问域名>
   HOMEPAGE_OIDC_CLIENT_ID=atrium
   HOMEPAGE_OIDC_CLIENT_SECRET=<表单里的 OIDC Client Secret>
   HOMEPAGE_OIDC_NAME=Authelia
   ```

   `HOMEPAGE_OIDC_ISSUER` 就是 Authelia 的访问地址，不要带路径。回调地址必须与表单里填的逐字一致，否则 Authelia 会拒绝跳转。

## 配置生成机制

容器每次启动时，入口脚本按表单环境变量重新生成数据目录下的 `configuration.yml` 与 `users_database.yml`，所以在 1Panel 里改表单（域名、管理员密码、OIDC 密钥等）后重建容器即生效。JWT / Session / 存储加密 / OIDC HMAC 密钥与 RSA 私钥在首次启动时生成到数据目录 `secrets/` 下，之后永不覆盖，升级不丢会话与二步绑定。

## 改密码

在 1Panel 应用表单里改管理员密码，保存并重建容器即可。OIDC Client Secret 同理，改完记得同步 Homepage 的环境变量。

## 数据目录与备份

数据目录包含 `configuration.yml`、`users_database.yml`、`db.sqlite3`（二步绑定、会话与 OIDC 授权记录）、`secrets/`（全部长期密钥，权限 600）。备份时整个数据目录一起备，`secrets/` 丢失会导致已绑定的二步验证与已签发令牌全部失效。

## 升级注意

- 升级前先备份数据目录。
- 本包版本目录与镜像 tag 一致（4.39.28），不要改成 latest。
- 会话存在内存里，容器重启后需要重新登录，这是正常现象。

## 相关链接

- 官网：https://www.authelia.com/
- 源码：https://github.com/authelia/authelia
- OIDC 客户端配置文档：https://www.authelia.com/configuration/identity-providers/openid-connect/clients/
