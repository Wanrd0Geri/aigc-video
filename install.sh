#!/usr/bin/env bash
# 把本仓库的两个入口（写稿 aigc-video、看片 aigc-video-review）挂到各个助手的 skills 目录（软链），大家读的是同一份文件。
# Claude Code 和 Codex 一定挂；Gemini 的 skills 目录已经存在时也一起挂。
# 可以重复运行。占着位置的旧链接或文件夹先搬到 ~/Documents/Codex/skill-backups/，不删除。不接收尾挂钩。
# 只从主线仓库 ${HOME}/Documents/Codex/aigc-video 的 main 分支安装：在 dev 工作区（aigc-video-dev）或别的分支上跑，会把
# 各个助手挂到还没测完的改动上，所以拒绝执行。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd -P)"
EXPECT="${HOME}/Documents/Codex/aigc-video"
EXPECT_REAL="$(cd "${EXPECT}" 2>/dev/null && pwd -P || echo "${EXPECT}")"
if [ "${ROOT}" != "${EXPECT_REAL}" ]; then
  echo "拒绝执行：install.sh 只从主线仓库 ${EXPECT} 安装，当前位置是 ${ROOT}。" >&2
  echo "dev 工作区的改动先测完、快进合并进 main，再到 ${EXPECT} 跑 bash install.sh；换机器请 git clone 到 ${EXPECT}。" >&2
  exit 1
fi
BRANCH="$(git -C "${ROOT}" rev-parse --abbrev-ref HEAD 2>/dev/null || echo "")"
if [ "${BRANCH}" != "main" ]; then
  echo "拒绝执行：当前分支是「${BRANCH:-不是 git 仓库}」，install.sh 只在 main 分支上安装（各个助手读的就是这份文件）。" >&2
  echo "先 git -C ${ROOT} switch main，再跑 bash install.sh。" >&2
  exit 1
fi
ENTRIES=(aigc-video aigc-video-review)
for n in "${ENTRIES[@]}"; do
  if [ ! -f "${ROOT}/${n}/SKILL.md" ]; then
    echo "停下：${ROOT}/${n} 里没有 SKILL.md，两个入口要放在一起。没有改动任何入口。" >&2
    exit 1
  fi
done
BK="${HOME}/Documents/Codex/skill-backups"
STAMP="$(date +%Y%m%d-%H%M%S)"
HOSTS=("${HOME}/.claude/skills" "${HOME}/.codex/skills")
if [ -d "${HOME}/.gemini/config/skills" ]; then HOSTS+=("${HOME}/.gemini/config/skills"); fi
for d in "${HOSTS[@]}"; do
  mkdir -p "${d}"
  case "${d}" in *"/.claude/"*) host=claude ;; *"/.codex/"*) host=codex ;; *) host=gemini ;; esac
  for n in "${ENTRIES[@]}"; do
    t="${d}/${n}"; src="${ROOT}/${n}"
    if [ -L "${t}" ] && [ "$(readlink "${t}")" = "${src}" ]; then echo "不用动 ${t}"; continue; fi
    if [ -L "${t}" ] || [ -e "${t}" ]; then
      old="${BK}/${n}-${host}-before-link-${STAMP}"
      mkdir -p "${BK}"
      if [ -L "${old}" ] || [ -e "${old}" ]; then echo "停下：备份位置已被占用 ${old}" >&2; exit 1; fi
      mv "${t}" "${old}"
      echo "旧入口搬到 ${old}"
    fi
    ln -s "${src}" "${t}"
    echo "已挂 ${t} -> ${src}"
  done
done
echo "装好了，重开会话生效。"
