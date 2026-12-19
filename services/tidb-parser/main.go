package main

import (
	"bytes"
	"encoding/json"
	"io"
	"os"
	"runtime/debug"
	"strings"
	"unicode/utf8"
)

const maxBytes = 1024 * 1024
const normalizationVersion = "tidb-restore-digest-v1"

type request struct {
	SQL string `json:"sql_text"`
}

type response struct {
	Status               string      `json:"status"`
	ErrorCode            string      `json:"error_code"`
	ParserVersion        string      `json:"parser_version"`
	NormalizationVersion string      `json:"normalization_version"`
	Statements           []statement `json:"statements"`
	WarningCount         int         `json:"warning_count"`
}

func main() {
	// Parser 的错误可能包含 SQL 原文，只输出稳定错误码。
	defer func() {
		if recover() != nil {
			emit(rejected("PARSER_ERROR"))
		}
	}()
	data, err := io.ReadAll(io.LimitReader(os.Stdin, maxBytes+1))
	if err != nil || len(data) > maxBytes || !utf8.Valid(data) {
		emit(rejected("INVALID_REQUEST"))
		return
	}
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.DisallowUnknownFields()
	var input request
	if decoder.Decode(&input) != nil || decoder.Decode(new(json.RawMessage)) != io.EOF ||
		strings.TrimSpace(input.SQL) == "" || utf8.RuneCountInString(input.SQL) > 100000 {
		emit(rejected("INVALID_REQUEST"))
		return
	}
	emit(parse(input.SQL))
}

func parserVersion() string {
	if info, ok := debug.ReadBuildInfo(); ok {
		for _, dep := range info.Deps {
			if dep.Path == "github.com/pingcap/tidb/pkg/parser" {
				return dep.Version
			}
		}
	}
	return "unknown"
}

func rejected(code string) response {
	return response{Status: "REJECTED", ErrorCode: code, ParserVersion: parserVersion(),
		NormalizationVersion: normalizationVersion, Statements: []statement{}}
}

func emit(result response) {
	encoded, err := json.Marshal(result)
	if err != nil || len(encoded) > maxBytes {
		encoded, _ = json.Marshal(rejected("PARSER_OUTPUT_LIMIT"))
	}
	_, _ = os.Stdout.Write(append(encoded, '\n'))
}
