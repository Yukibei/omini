#!/usr/bin/env bash
set -euo pipefail
set +x
cd "$(dirname "${BASH_SOURCE[0]}")/../.."
umask 077
mkdir -p logs
case "${1:-deepseek}" in
  deepseek)
    endpoint=https://api.deepseek.com
    model=deepseek-flash
    mode=deepseek ;;
  relay)
    read -rp '中转站 HTTPS Base URL（含必要的 /v1）> ' endpoint
    read -rp '模型名 > ' model
    read -rp '输出协议 json_mode 或 json_schema [json_mode] > ' mode
    mode=${mode:-json_mode}
    [[ "$mode" == json_mode || "$mode" == json_schema ]] || exit 1 ;;
  *) echo '用法 bash scripts/ai/configure.sh [deepseek|relay]' >&2; exit 2 ;;
esac
[[ "$endpoint" =~ ^https://[a-zA-Z0-9.-]+(:[0-9]+)?(/[a-zA-Z0-9._/-]*)?$ && "$model" =~ ^[^[:space:]]{1,128}$ ]] || {
  echo '请检查地址和模型名，地址里不能含凭据或查询串。' >&2; exit 1;
}
echo "目标 $endpoint  模型 $model  协议 $mode"
echo '配置将按当前 Windows 用户加密保存在本机 LocalAppData/omini。输入时不回显。'
read -rsp 'API Key > ' key
printf '\n'
[[ -n "$key" && "$key" != *[[:space:]]* ]] || { echo '密钥为空或有空白字符。' >&2; exit 1; }
printf '%s\n' "$endpoint" "$model" "$mode" "$key" |
  powershell.exe -NoProfile -NonInteractive -File "$(cygpath -w scripts/ai/Save-Model.ps1)"
unset key
echo '本地配置已保存，未发起请求。' | tee -a logs/ai.log
