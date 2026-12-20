export PATH=$PATH:/home/fred9303/.hermes/hermes-agent/.venv/bin

# Hermes Agent — ensure ~/.local/bin is on PATH
export PATH="$HOME/.local/bin:$PATH"
export HERMES_REDACT_SECRETS=false

# ── Hermes config set 후킹 (B방안: 설정변경 시 자동 verify + 허구키 차단) ──
# 1) 언어 강제는 SOUL.md 경로뿐. config 키(display.language/agent.language/
#    agent.persona_prompt_file/agent.system_prompt)로 언어 강제하려는 시도는
#    구조적으로 차단 (gateway 재기동 시 전부 유실되므로 무의미).
# 2) 그 외 config set 은 적용 후 hermes-config-verify.sh 자동 호출.
#    FAIL 나오면 경고 (에이전트가 "완료"라 치고 빠지는 것 구조적 차단).
# 3) 세션 시작 시(대화형 셸) SOUL.md 일치 검증 자동 실행.

# ── Hermes 핵심 명령어 ──
keycount() { python3 ~/.hermes/scripts/verify_key_counts.py; }
syncbots() { python3 /tmp/hermes-verify-bot-sync.py; }
_hermes_real="$(command -v hermes)"

# 허구 키 블랙리스트 (언어 강제와 무관하게 무용지물인 키)
_hermes_dead_keys="display.language agent.language agent.persona_prompt_file agent.system_prompt agent.personalities"

_hermes_is_dead_key() {
  local k="$1"
  for d in $_hermes_dead_keys; do
    [ "$k" = "$d" ] && return 0
  done
  return 1
}

# ── LSP 경로 상수 (S-02: 전역 매칭 → hermes LSP만) ──
_hermes_lsp_pat="$HOME/.hermes/profiles/.*/lsp/bin"

# ── config set 가드 (S-03: 함수 분리) ──
_hermes_guard_config() {
  local key="$3" val="$4" prof=""
  shift 4
  while [ $# -gt 0 ]; do
    case "$1" in
      --profile) prof="$2"; shift 2;;
      *) shift;;
    esac
  done
  if _hermes_is_dead_key "$key"; then
    echo "  ✗ [차단] '$key' 는 gateway 재기동 시 유실되는 무용 키." >&2
    echo "    언어 강제는 SOUL.md 경로뿐: cp ~/.hermes/SOUL.md ~/.hermes/profiles/<bot>/SOUL.md" >&2
    return 1
  fi
  command "$_hermes_real" config set "$key" "$val" ${prof:+--profile "$prof"}
  local rc=$?
  if [ $rc -eq 0 ] && [ -x "$HOME/hermes-config-verify.sh" ] && [ -n "$prof" ]; then
    echo "  ┌─ [auto-verify] '$key' 적용 후 검증 ($prof)"
    bash "$HOME/hermes-config-verify.sh" "$prof" 2>&1 | grep -E '\[FAIL\]|\[PASS\]|결과' | sed 's/^/  │ /'
    echo "  └─ 적용 완료 보고는 위 검증 통과 후에만"
  fi
  return $rc
}

# ── LSP 정리 (S-03 분리 + S-02 경로스코프 + S-04 로그) ──
_hermes_cleanup_lsp() {
  local before="$1" new
  new=$(comm -13 <(echo "$before") <(pgrep -f "$_hermes_lsp_pat" 2>/dev/null | sort))
  if [ -n "$new" ]; then
    kill $new 2>/dev/null
    logger -t hermes-lsp "cleanup(shell=$$): killed $(echo $new | tr '\n' ' ')"
  fi
}

# ── hermes() 라우팅 전용 (S-03) ──
hermes() {
  # config set → 가드
  if [ "$1" = "config" ] && [ "$2" = "set" ]; then
    _hermes_guard_config "$@"
    return $?
  fi

  # LSP 생명주기: systemd cgroup scope 우선 (S-06)
  # cgroup 소속 시 SIGHUP/SIGKILL/OOM 모두 systemd가 자동 정리
  if command -v systemd-run >/dev/null 2>&1 && [ -S "/run/user/$(id -u)/systemd/private" ]; then
    systemd-run --scope --user -q "$_hermes_real" "$@"
    local rc=$?
    logger -t hermes-lsp "scope-exit(rc=$rc, shell=$$)"
    return $rc
  fi

  # 폴백: EXIT trap + 경로 스코프 diff
  local _hermes_lsp_snap
  _hermes_lsp_snap=$(pgrep -f "$_hermes_lsp_pat" 2>/dev/null | sort)
  trap '_hermes_cleanup_lsp "$_hermes_lsp_snap"' EXIT
  command "$_hermes_real" "$@"
  local rc=$?
  _hermes_cleanup_lsp "$_hermes_lsp_snap"
  trap - EXIT
  return $rc
}

# 세션 시작 시 SOUL.md 일치 검증 (대화형 셸만, cron/비대화형 제외)
if [ -t 1 ] && [ -x "$HOME/hermes-config-verify.sh" ]; then
  # 조용히: FAIL 없으면 출력 없음, FAIL 있으면 경고
  _soul_check=$(bash "$HOME/hermes-config-verify.sh" 2>&1)
  if echo "$_soul_check" | grep -q '\[FAIL\]'; then
    echo "⚠ [SOUL.md 불일치] 다음 세션 시작 전 확인 필요:"
    echo "$_soul_check" | grep '\[FAIL\]' | sed 's/^/  /'
  fi
fi

# ---- hermes_req_new: 템플릿 기반 REQ 생성 ----
hermes_req_new() {
  local tpl_name="$1"; shift
  if [[ -z "$tpl_name" ]]; then
    echo "Usage: hermes-req-new <템플릿명> [KEY=VALUE ...]"
    return 1
  fi
  local tpl_path="$HOME/.hermes/governance/templates/REQ-${tpl_name}.md"
  if [[ ! -f "$tpl_path" ]]; then
    echo "템플릿을 찾을 수 없습니다: $tpl_path"
    return 1
  fi
  export date="$(date +%Y%m%d)"
  export slug="misc"
  while [[ $# -gt 0 ]]; do
    case "$1" in
      *=*) export "${1%%=*}"="${1#*=}" ;;
      *) echo "경고: 무시된 인자 $1" ;;
    esac
    shift
  done
  local out="$HOME/.hermes/governance/requests/REQ-${date}-${tpl_name}-${slug}.md"
  envsubst < "$tpl_path" > "$out"
  echo "✅ 생성: $out"
}
export HERMES_PROMPT_TIER=core
export PATH="$HOME/.hermes/scripts:$PATH"

# 세션 시작 자동 조회 훅
if [ -t 1 ] && [ -x "$HOME/.hermes/scripts/session_start_lookup.py" ]; then
  python3 "$HOME/.hermes/scripts/session_start_lookup.py" >/dev/null 2>&1 || true
fi
# Hermes Agent bash completion
# Add to ~/.bashrc:
#   eval "$(hermes completion bash)"

_hermes_profiles() {
    local profiles_dir="$HOME/.hermes/profiles"
    local profiles="default"
    if [ -d "$profiles_dir" ]; then
        for f in "$profiles_dir"/*/; do
            [ -d "$f" ] && profiles="$profiles $(basename "$f")"
        done
    fi
    echo "$profiles"
}

_hermes_completion() {
    local cur prev
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev="${COMP_WORDS[COMP_CWORD-1]}"

    # Complete profile names after -p / --profile
    if [[ "$prev" == "-p" || "$prev" == "--profile" ]]; then
        COMPREPLY=($(compgen -W "$(_hermes_profiles)" -- "$cur"))
        return
    fi

    if [[ $COMP_CWORD -ge 2 ]]; then
        case "${COMP_WORDS[1]}" in
        acp)
            COMPREPLY=($(compgen -W "-h --help --accept-hooks --version --check --setup --setup-browser --yes -y" -- "$cur"))
            return
            ;;
        auth)
            COMPREPLY=($(compgen -W "add list logout remove reset spotify status" -- "$cur"))
            return
            ;;
        backup)
            COMPREPLY=($(compgen -W "-h --help -o --output -q --quick -l --label" -- "$cur"))
            return
            ;;
        bundles)
            COMPREPLY=($(compgen -W "create delete list reload show" -- "$cur"))
            return
            ;;
        chat)
            COMPREPLY=($(compgen -W "-h --help -q --query --image -m --model -t --toolsets -s --skills --provider -v --verbose -Q --quiet --resume -r --no-restore-cwd --continue -c --worktree -w --accept-hooks --checkpoints --max-turns --yolo --pass-session-id --ignore-user-config --ignore-rules --safe-mode --source --tui --cli --dev" -- "$cur"))
            return
            ;;
        checkpoints)
            COMPREPLY=($(compgen -W "clear clear-legacy list prune status" -- "$cur"))
            return
            ;;
        claw)
            COMPREPLY=($(compgen -W "cleanup migrate" -- "$cur"))
            return
            ;;
        completion)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        computer-use)
            COMPREPLY=($(compgen -W "doctor install permissions status" -- "$cur"))
            return
            ;;
        config)
            COMPREPLY=($(compgen -W "check edit env-path get migrate path set show unset" -- "$cur"))
            return
            ;;
        console)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        cron)
            COMPREPLY=($(compgen -W "create edit list pause remove resume run runs status tick" -- "$cur"))
            return
            ;;
        curator)
            COMPREPLY=($(compgen -W "archive backup list-archived pause pin prune restore resume rollback run status unpin usage" -- "$cur"))
            return
            ;;
        dashboard)
            COMPREPLY=($(compgen -W "register" -- "$cur"))
            return
            ;;
        debug)
            COMPREPLY=($(compgen -W "delete share" -- "$cur"))
            return
            ;;
        desktop)
            COMPREPLY=($(compgen -W "-h --help --source --build-only --fake-boot --ignore-existing --hermes-root --cwd --skip-build --force-build" -- "$cur"))
            return
            ;;
        doctor)
            COMPREPLY=($(compgen -W "-h --help --fix --ack" -- "$cur"))
            return
            ;;
        dump)
            COMPREPLY=($(compgen -W "-h --help --show-keys" -- "$cur"))
            return
            ;;
        fallback)
            COMPREPLY=($(compgen -W "add clear list remove" -- "$cur"))
            return
            ;;
        gateway)
            COMPREPLY=($(compgen -W "enroll install list migrate-legacy restart run setup start status stop uninstall" -- "$cur"))
            return
            ;;
        hooks)
            COMPREPLY=($(compgen -W "doctor list revoke test" -- "$cur"))
            return
            ;;
        import)
            COMPREPLY=($(compgen -W "-h --help --force -f" -- "$cur"))
            return
            ;;
        insights)
            COMPREPLY=($(compgen -W "-h --help --days --source" -- "$cur"))
            return
            ;;
        journey)
            COMPREPLY=($(compgen -W "delete edit list" -- "$cur"))
            return
            ;;
        kanban)
            COMPREPLY=($(compgen -W "archive assign assignees attach attach-rm attachments block boards claim comment complete context create daemon decompose diagnostics dispatch edit gc heartbeat init link list log notify-list notify-subscribe notify-unsubscribe promote reassign reclaim runs schedule show specify stats swarm tail unblock unlink watch" -- "$cur"))
            return
            ;;
        logout)
            COMPREPLY=($(compgen -W "-h --help --provider" -- "$cur"))
            return
            ;;
        logs)
            COMPREPLY=($(compgen -W "-h --help -n --lines -f --follow --level --session --since --component" -- "$cur"))
            return
            ;;
        lsp)
            COMPREPLY=($(compgen -W "install install-all list restart status which" -- "$cur"))
            return
            ;;
        mcp)
            COMPREPLY=($(compgen -W "add catalog configure install list login picker reauth remove serve test" -- "$cur"))
            return
            ;;
        memory)
            COMPREPLY=($(compgen -W "off reset setup status" -- "$cur"))
            return
            ;;
        migrate)
            COMPREPLY=($(compgen -W "xai" -- "$cur"))
            return
            ;;
        moa)
            COMPREPLY=($(compgen -W "configure delete list" -- "$cur"))
            return
            ;;
        model)
            COMPREPLY=($(compgen -W "-h --help --refresh --portal-url --inference-url --client-id --scope --no-browser --timeout --ca-bundle --insecure" -- "$cur"))
            return
            ;;
        pairing)
            COMPREPLY=($(compgen -W "approve clear-pending list revoke" -- "$cur"))
            return
            ;;
        pets)
            COMPREPLY=($(compgen -W "doctor install list off remove scale select show" -- "$cur"))
            return
            ;;
        plugins)
            COMPREPLY=($(compgen -W "disable enable install list remove update" -- "$cur"))
            return
            ;;
        portal)
            COMPREPLY=($(compgen -W "info login open tools" -- "$cur"))
            return
            ;;
        postinstall)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        profile)
            case "$prev" in
                profile)
                    COMPREPLY=($(compgen -W "alias create delete describe export import info install list rename show update use" -- "$cur"))
                    return
                    ;;
                use|delete|show|alias|rename|export)
                    COMPREPLY=($(compgen -W "$(_hermes_profiles)" -- "$cur"))
                    return
                    ;;
            esac
            ;;
        project)
            COMPREPLY=($(compgen -W "add-folder archive bind-board create list remove-folder rename restore set-primary show use" -- "$cur"))
            return
            ;;
        prompt-size)
            COMPREPLY=($(compgen -W "-h --help --platform --json" -- "$cur"))
            return
            ;;
        proxy)
            COMPREPLY=($(compgen -W "providers start status" -- "$cur"))
            return
            ;;
        secrets)
            COMPREPLY=($(compgen -W "bitwarden onepassword" -- "$cur"))
            return
            ;;
        security)
            COMPREPLY=($(compgen -W "audit" -- "$cur"))
            return
            ;;
        send)
            COMPREPLY=($(compgen -W "-h --help -t --to -f --file -s --subject -l --list -q --quiet --json" -- "$cur"))
            return
            ;;
        serve)
            COMPREPLY=($(compgen -W "-h --help --port --host --insecure --skip-build --isolated --open-profile --stop --status --no-open" -- "$cur"))
            return
            ;;
        sessions)
            COMPREPLY=($(compgen -W "archive browse delete export list optimize prune rename repair stats" -- "$cur"))
            return
            ;;
        setup)
            COMPREPLY=($(compgen -W "-h --help --non-interactive --reset --reconfigure --quick --portal" -- "$cur"))
            return
            ;;
        skills)
            COMPREPLY=($(compgen -W "audit browse check config diff inspect install list list-modified opt-in opt-out publish repair-official reset search snapshot tap uninstall update" -- "$cur"))
            return
            ;;
        slack)
            COMPREPLY=($(compgen -W "manifest" -- "$cur"))
            return
            ;;
        status)
            COMPREPLY=($(compgen -W "-h --help --all --deep" -- "$cur"))
            return
            ;;
        tools)
            COMPREPLY=($(compgen -W "disable enable list post-setup" -- "$cur"))
            return
            ;;
        uninstall)
            COMPREPLY=($(compgen -W "-h --help --full --gui --gui-summary --yes -y --dry-run" -- "$cur"))
            return
            ;;
        update)
            COMPREPLY=($(compgen -W "-h --help --gateway --check --no-backup --backup --yes -y --branch --force --force-venv" -- "$cur"))
            return
            ;;
        version)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        webhook)
            COMPREPLY=($(compgen -W "list remove subscribe test" -- "$cur"))
            return
            ;;
        whatsapp)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        whatsapp-cloud)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        esac
    fi

    if [[ $COMP_CWORD -eq 1 ]]; then
        COMPREPLY=($(compgen -W "acp auth backup bundles chat checkpoints claw completion computer-use config console cron curator dashboard debug desktop doctor dump fallback gateway hooks import insights journey kanban logout logs lsp mcp memory migrate moa model pairing pets plugins portal postinstall profile project prompt-size proxy secrets security send serve sessions setup skills slack status tools uninstall update version webhook whatsapp whatsapp-cloud" -- "$cur"))
    fi
}
complete -F _hermes_completion hermes
# Hermes Agent bash completion
# Add to ~/.bashrc:
#   eval "$(hermes completion bash)"

_hermes_profiles() {
    local profiles_dir="$HOME/.hermes/profiles"
    local profiles="default"
    if [ -d "$profiles_dir" ]; then
        for f in "$profiles_dir"/*/; do
            [ -d "$f" ] && profiles="$profiles $(basename "$f")"
        done
    fi
    echo "$profiles"
}

_hermes_completion() {
    local cur prev
    COMPREPLY=()
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev="${COMP_WORDS[COMP_CWORD-1]}"

    # Complete profile names after -p / --profile
    if [[ "$prev" == "-p" || "$prev" == "--profile" ]]; then
        COMPREPLY=($(compgen -W "$(_hermes_profiles)" -- "$cur"))
        return
    fi

    if [[ $COMP_CWORD -ge 2 ]]; then
        case "${COMP_WORDS[1]}" in
        acp)
            COMPREPLY=($(compgen -W "-h --help --accept-hooks --version --check --setup --setup-browser --yes -y" -- "$cur"))
            return
            ;;
        auth)
            COMPREPLY=($(compgen -W "add list logout remove reset spotify status" -- "$cur"))
            return
            ;;
        backup)
            COMPREPLY=($(compgen -W "-h --help -o --output -q --quick -l --label" -- "$cur"))
            return
            ;;
        bundles)
            COMPREPLY=($(compgen -W "create delete list reload show" -- "$cur"))
            return
            ;;
        chat)
            COMPREPLY=($(compgen -W "-h --help -q --query --image -m --model -t --toolsets -s --skills --provider -v --verbose -Q --quiet --resume -r --no-restore-cwd --continue -c --worktree -w --accept-hooks --checkpoints --max-turns --yolo --pass-session-id --ignore-user-config --ignore-rules --safe-mode --source --tui --cli --dev" -- "$cur"))
            return
            ;;
        checkpoints)
            COMPREPLY=($(compgen -W "clear clear-legacy list prune status" -- "$cur"))
            return
            ;;
        claw)
            COMPREPLY=($(compgen -W "cleanup migrate" -- "$cur"))
            return
            ;;
        completion)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        computer-use)
            COMPREPLY=($(compgen -W "doctor install permissions status" -- "$cur"))
            return
            ;;
        config)
            COMPREPLY=($(compgen -W "check edit env-path get migrate path set show unset" -- "$cur"))
            return
            ;;
        console)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        cron)
            COMPREPLY=($(compgen -W "create edit list pause remove resume run runs status tick" -- "$cur"))
            return
            ;;
        curator)
            COMPREPLY=($(compgen -W "archive backup list-archived pause pin prune restore resume rollback run status unpin usage" -- "$cur"))
            return
            ;;
        dashboard)
            COMPREPLY=($(compgen -W "register" -- "$cur"))
            return
            ;;
        debug)
            COMPREPLY=($(compgen -W "delete share" -- "$cur"))
            return
            ;;
        desktop)
            COMPREPLY=($(compgen -W "-h --help --source --build-only --fake-boot --ignore-existing --hermes-root --cwd --skip-build --force-build" -- "$cur"))
            return
            ;;
        doctor)
            COMPREPLY=($(compgen -W "-h --help --fix --ack" -- "$cur"))
            return
            ;;
        dump)
            COMPREPLY=($(compgen -W "-h --help --show-keys" -- "$cur"))
            return
            ;;
        fallback)
            COMPREPLY=($(compgen -W "add clear list remove" -- "$cur"))
            return
            ;;
        gateway)
            COMPREPLY=($(compgen -W "enroll install list migrate-legacy restart run setup start status stop uninstall" -- "$cur"))
            return
            ;;
        hooks)
            COMPREPLY=($(compgen -W "doctor list revoke test" -- "$cur"))
            return
            ;;
        import)
            COMPREPLY=($(compgen -W "-h --help --force -f" -- "$cur"))
            return
            ;;
        insights)
            COMPREPLY=($(compgen -W "-h --help --days --source" -- "$cur"))
            return
            ;;
        journey)
            COMPREPLY=($(compgen -W "delete edit list" -- "$cur"))
            return
            ;;
        kanban)
            COMPREPLY=($(compgen -W "archive assign assignees attach attach-rm attachments block boards claim comment complete context create daemon decompose diagnostics dispatch edit gc heartbeat init link list log notify-list notify-subscribe notify-unsubscribe promote reassign reclaim runs schedule show specify stats swarm tail unblock unlink watch" -- "$cur"))
            return
            ;;
        logout)
            COMPREPLY=($(compgen -W "-h --help --provider" -- "$cur"))
            return
            ;;
        logs)
            COMPREPLY=($(compgen -W "-h --help -n --lines -f --follow --level --session --since --component" -- "$cur"))
            return
            ;;
        lsp)
            COMPREPLY=($(compgen -W "install install-all list restart status which" -- "$cur"))
            return
            ;;
        mcp)
            COMPREPLY=($(compgen -W "add catalog configure install list login picker reauth remove serve test" -- "$cur"))
            return
            ;;
        memory)
            COMPREPLY=($(compgen -W "off reset setup status" -- "$cur"))
            return
            ;;
        migrate)
            COMPREPLY=($(compgen -W "xai" -- "$cur"))
            return
            ;;
        moa)
            COMPREPLY=($(compgen -W "configure delete list" -- "$cur"))
            return
            ;;
        model)
            COMPREPLY=($(compgen -W "-h --help --refresh --portal-url --inference-url --client-id --scope --no-browser --timeout --ca-bundle --insecure" -- "$cur"))
            return
            ;;
        pairing)
            COMPREPLY=($(compgen -W "approve clear-pending list revoke" -- "$cur"))
            return
            ;;
        pets)
            COMPREPLY=($(compgen -W "doctor install list off remove scale select show" -- "$cur"))
            return
            ;;
        plugins)
            COMPREPLY=($(compgen -W "disable enable install list remove update" -- "$cur"))
            return
            ;;
        portal)
            COMPREPLY=($(compgen -W "info login open tools" -- "$cur"))
            return
            ;;
        postinstall)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        profile)
            case "$prev" in
                profile)
                    COMPREPLY=($(compgen -W "alias create delete describe export import info install list rename show update use" -- "$cur"))
                    return
                    ;;
                use|delete|show|alias|rename|export)
                    COMPREPLY=($(compgen -W "$(_hermes_profiles)" -- "$cur"))
                    return
                    ;;
            esac
            ;;
        project)
            COMPREPLY=($(compgen -W "add-folder archive bind-board create list remove-folder rename restore set-primary show use" -- "$cur"))
            return
            ;;
        prompt-size)
            COMPREPLY=($(compgen -W "-h --help --platform --json" -- "$cur"))
            return
            ;;
        proxy)
            COMPREPLY=($(compgen -W "providers start status" -- "$cur"))
            return
            ;;
        secrets)
            COMPREPLY=($(compgen -W "bitwarden onepassword" -- "$cur"))
            return
            ;;
        security)
            COMPREPLY=($(compgen -W "audit" -- "$cur"))
            return
            ;;
        send)
            COMPREPLY=($(compgen -W "-h --help -t --to -f --file -s --subject -l --list -q --quiet --json" -- "$cur"))
            return
            ;;
        serve)
            COMPREPLY=($(compgen -W "-h --help --port --host --insecure --skip-build --isolated --open-profile --stop --status --no-open" -- "$cur"))
            return
            ;;
        sessions)
            COMPREPLY=($(compgen -W "archive browse delete export list optimize prune rename repair stats" -- "$cur"))
            return
            ;;
        setup)
            COMPREPLY=($(compgen -W "-h --help --non-interactive --reset --reconfigure --quick --portal" -- "$cur"))
            return
            ;;
        skills)
            COMPREPLY=($(compgen -W "audit browse check config diff inspect install list list-modified opt-in opt-out publish repair-official reset search snapshot tap uninstall update" -- "$cur"))
            return
            ;;
        slack)
            COMPREPLY=($(compgen -W "manifest" -- "$cur"))
            return
            ;;
        status)
            COMPREPLY=($(compgen -W "-h --help --all --deep" -- "$cur"))
            return
            ;;
        tools)
            COMPREPLY=($(compgen -W "disable enable list post-setup" -- "$cur"))
            return
            ;;
        uninstall)
            COMPREPLY=($(compgen -W "-h --help --full --gui --gui-summary --yes -y --dry-run" -- "$cur"))
            return
            ;;
        update)
            COMPREPLY=($(compgen -W "-h --help --gateway --check --no-backup --backup --yes -y --branch --force --force-venv" -- "$cur"))
            return
            ;;
        version)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        webhook)
            COMPREPLY=($(compgen -W "list remove subscribe test" -- "$cur"))
            return
            ;;
        whatsapp)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        whatsapp-cloud)
            COMPREPLY=($(compgen -W "-h --help" -- "$cur"))
            return
            ;;
        esac
    fi

    if [[ $COMP_CWORD -eq 1 ]]; then
        COMPREPLY=($(compgen -W "acp auth backup bundles chat checkpoints claw completion computer-use config console cron curator dashboard debug desktop doctor dump fallback gateway hooks import insights journey kanban logout logs lsp mcp memory migrate moa model pairing pets plugins portal postinstall profile project prompt-size proxy secrets security send serve sessions setup skills slack status tools uninstall update version webhook whatsapp whatsapp-cloud" -- "$cur"))
    fi
}

complete -F _hermes_completion hermes
complete -F _hermes_completion hermes
# Hermes 세션 종료 자동정리 훅
[ -t 1 ] && [ -x "$HOME/.hermes/scripts/session_cleanup_protocol.sh" ] && bash "$HOME/.hermes/scripts/session_cleanup_protocol.sh" >/dev/null 2>&1 || true

# Node 26 for Hermes 0.20
export PATH="$HOME/.local/lib/node/bin:$PATH"
export HERMES_HOME=/home/fred9303/.hermes

# Hermes 작업 임시 경로 (2026-08-21 구조 교정)
export TMPDIR=/home/fred9303/.hermes/tmp
export XDG_RUNTIME_DIR=/run/user/1000


# Added by Antigravity CLI installer
export PATH="/home/fred9303/.local/bin:$PATH"

# >>> N100_TOOLS_ENV >>>
export PATH="/home/fred9303/.hermes/bin:$PATH"
export NTFY_URL="http://127.0.0.1:8093/jiwoo-alert"
export STIRLING_URL="http://127.0.0.1:8081"
export MEILI_URL="http://127.0.0.1:7700"
export MEILI_MASTER_KEY="jiwoo_meili_n100_master_2026"
export BGUTIL_URL="http://127.0.0.1:4416"
# <<< N100_TOOLS_ENV <<<
