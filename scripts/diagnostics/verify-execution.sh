#!/usr/bin/env bash
set -euo pipefail
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_root="$(cd "$script_dir/../.." && pwd)"
mkdir -p "$project_root/logs"
exec > >(tee -a "$project_root/logs/verify-execution.log") 2>&1
source "$project_root/scripts/local/maven.sh"
mvn -o -f "$project_root/services/java-api/pom.xml" -Dtest=PythonReviewClientTest test
