#!/bin/bash
# 无表单版：变量填在 data/hub.env（应用数据目录，升级不覆盖）。
# 首次生成时如旧版 .env 还在，自动把旧表单填过的值迁过来，已填过的不动。
mkdir -p data
if [ ! -f data/hub.env ] && [ -f data/hub.env.example ]; then
  cp data/hub.env.example data/hub.env
  if [ -f .env ]; then
    while IFS='=' read -r key value; do
      case "$key" in ''|'#'*|CONTAINER_NAME|PANEL_APP_PORT_HTTP) continue;; esac
      if grep -q "^${key}=" data/hub.env && [ -n "$value" ]; then
        sed -i "s|^${key}=.*|${key}=${value}|" data/hub.env
      fi
    done < .env
    echo "已生成 data/hub.env 并迁入旧表单的值，请核对后重启应用。"
  else
    echo "已生成 data/hub.env，请填好变量后重启应用。"
  fi
fi
# 升级补新变量：模板里有、hub.env 里缺的键追加到文件末尾（值取模板默认，
# 密钥类为空待填），已有的键一律不动。
if [ -f data/hub.env ] && [ -f data/hub.env.example ]; then
  while IFS='=' read -r key value; do
    case "$key" in ''|'#'*) continue;; esac
    if ! grep -q "^${key}=" data/hub.env; then
      echo "${key}=${value}" >> data/hub.env
      echo "已为 data/hub.env 追加新变量 ${key}，请按需填写后重启应用。"
    fi
  done < data/hub.env.example
fi

# hub.env 含全部密钥：收紧权限，只让容器 nobody 用户与宿主机 root 读。
if [ -f data/hub.env ]; then
  chown 65534:65534 data/hub.env 2>/dev/null || true
  chmod 600 data/hub.env 2>/dev/null || true
fi
