tcl_run_dir() {
  echo "$1/tcl_runs/$2.$(date +%Y%m%d_%H%M%S).$$.$RANDOM"
}
tcl_stage() {
  local d=$1 f b
  shift
  [ -e "$d" ] && { echo "tcl_stage: $d exists" >&2; return 1; }
  mkdir -p "$d" || return 1
  for f in "$@"; do
    b=$(basename "$f")
    cp "$f" "$d/$b" || return 1
    (cd "$d" && md5sum "$b") >> "$d/tcl_md5.txt" || return 1
  done
}
