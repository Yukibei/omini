package main

import (
	"sort"
	"strings"

	"github.com/pingcap/tidb/pkg/parser"
	"github.com/pingcap/tidb/pkg/parser/ast"
	"github.com/pingcap/tidb/pkg/parser/format"
	_ "github.com/pingcap/tidb/pkg/parser/test_driver"
)

type tableRef struct {
	Schema string `json:"schema_name"`
	Name   string `json:"table_name"`
}

type statement struct {
	Index               int        `json:"index"`
	Kind                string     `json:"kind"`
	HasWhere            *bool      `json:"has_where"`
	Feature             string     `json:"feature"`
	Tables              []tableRef `json:"tables"`
	NormalizedSQL       string     `json:"normalized_sql"`
	TemplateFingerprint string     `json:"template_fingerprint"`
}

func parse(sql string) response {
	nodes, warnings, err := parser.New().ParseSQL(sql)
	if err != nil {
		return rejected("SQL_PARSE_ERROR")
	}
	if len(nodes) == 0 || len(nodes) > 50 {
		return rejected("STATEMENT_LIMIT")
	}
	result := response{Status: "PARSED", ParserVersion: parserVersion(),
		NormalizationVersion: normalizationVersion, Statements: []statement{}, WarningCount: len(warnings)}
	for index, node := range nodes {
		var restored strings.Builder
		if node.Restore(format.NewRestoreCtx(format.DefaultRestoreFlags, &restored)) != nil {
			return rejected("PARSER_ERROR")
		}
		normalized, digest := parser.NormalizeDigest(restored.String())
		visitor := &tableVisitor{seen: make(map[tableRef]bool), tables: []tableRef{}}
		if _, ok := node.Accept(visitor); !ok || len(visitor.tables) > 100 {
			return rejected("PARSER_OUTPUT_LIMIT")
		}
		sort.Slice(visitor.tables, func(i, j int) bool {
			left, right := visitor.tables[i], visitor.tables[j]
			if left.Schema != right.Schema {
				return left.Schema < right.Schema
			}
			return left.Name < right.Name
		})
		kind, where := classify(node)
		result.Statements = append(result.Statements, statement{index + 1, kind, where, statementFeature(node),
			visitor.tables, normalized, digest.String()})
	}
	return result
}

func classify(node ast.StmtNode) (string, *bool) {
	var kind string
	var predicate ast.ExprNode
	switch n := node.(type) {
	case *ast.UpdateStmt:
		kind, predicate = "UPDATE", n.Where
	case *ast.DeleteStmt:
		kind, predicate = "DELETE", n.Where
	case *ast.SelectStmt:
		kind, predicate = "SELECT", n.Where
	case *ast.SetOprStmt:
		return "SELECT_SET", nil
	case *ast.InsertStmt:
		return "INSERT", nil
	case ast.DDLNode:
		return "DDL", nil
	default:
		return "OTHER", nil
	}
	hasWhere := predicate != nil
	return kind, &hasWhere
}

type tableVisitor struct {
	seen   map[tableRef]bool
	tables []tableRef
}

func (v *tableVisitor) Enter(node ast.Node) (ast.Node, bool) {
	if table, ok := node.(*ast.TableName); ok {
		ref := tableRef{table.Schema.O, table.Name.O}
		if !v.seen[ref] {
			v.seen[ref] = true
			v.tables = append(v.tables, ref)
		}
	}
	return node, false
}

func (v *tableVisitor) Leave(node ast.Node) (ast.Node, bool) { return node, true }
