# 本机 Maven 安装目录随盘符移动，优先使用安装目录内现有的依赖缓存。
if command -v cygpath >/dev/null 2>&1; then
  maven_cache="$(cd "$(dirname "$(command -v mvn)")/.." && pwd)/REPO"
  if [[ -d "$maven_cache" && "${MAVEN_OPTS:-}" != *-Dmaven.repo.local=* ]]; then
    export MAVEN_OPTS="${MAVEN_OPTS:-} -Dmaven.repo.local=$(cygpath -m "$maven_cache")"
  fi
fi
