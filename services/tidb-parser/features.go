package main

import (
	"github.com/pingcap/tidb/pkg/parser/ast"
	"github.com/pingcap/tidb/pkg/parser/opcode"
)

func statementFeature(node ast.StmtNode) string {
	switch n := node.(type) {
	case *ast.DropDatabaseStmt:
		return "DROP_DATABASE"
	case *ast.DropTableStmt:
		if !n.IsView {
			return "DROP_TABLE"
		}
	case *ast.TruncateTableStmt:
		return "TRUNCATE_TABLE"
	case *ast.AlterTableStmt:
		for _, spec := range n.Specs {
			if spec.Tp == ast.AlterTableDropColumn {
				return "DROP_COLUMN"
			}
		}
	case *ast.UpdateStmt:
		return writeFeature(n.Where)
	case *ast.DeleteStmt:
		return writeFeature(n.Where)
	}
	return "NONE"
}

func ungroup(expr ast.ExprNode) ast.ExprNode {
	for {
		group, ok := expr.(*ast.ParenthesesExpr)
		if !ok {
			return expr
		}
		expr = group.Expr
	}
}

func writeFeature(where ast.ExprNode) string {
	if alwaysTrue(where) {
		return "CONSTANT_TRUE"
	}
	root, ok := ungroup(where).(*ast.BinaryOperationExpr)
	if ok && root.Op == opcode.LogicOr && hasConjunctiveBranch(root) {
		return "OR_WITH_AND"
	}
	return "NONE"
}

// 只展开最外层 OR，不把共同约束下的嵌套 OR 当作独立写入分支。
func hasConjunctiveBranch(expr ast.ExprNode) bool {
	node, ok := ungroup(expr).(*ast.BinaryOperationExpr)
	if !ok {
		return false
	}
	return node.Op == opcode.LogicAnd || (node.Op == opcode.LogicOr &&
		(hasConjunctiveBranch(node.L) || hasConjunctiveBranch(node.R)))
}

func literal(expr ast.ExprNode) ast.ValueExpr {
	value, _ := ungroup(expr).(ast.ValueExpr)
	return value
}

// 只比较同类型字面量，避免推断 NULL、跨类型转换与列的语义。
func equalLiterals(left, right ast.ValueExpr) bool {
	if left == nil || right == nil {
		return false
	}
	switch value := left.GetValue().(type) {
	case int64:
		other, ok := right.GetValue().(int64)
		return ok && value == other
	case string:
		other, ok := right.GetValue().(string)
		return ok && value == other &&
			left.GetType().GetCharset() == right.GetType().GetCharset() &&
			left.GetType().GetCollate() == right.GetType().GetCollate()
	}
	return false
}

func alwaysTrue(expr ast.ExprNode) bool {
	switch n := expr.(type) {
	case *ast.ParenthesesExpr:
		return alwaysTrue(n.Expr)
	case *ast.BinaryOperationExpr:
		switch n.Op {
		case opcode.LogicOr:
			return alwaysTrue(n.L) || alwaysTrue(n.R)
		case opcode.LogicAnd:
			return alwaysTrue(n.L) && alwaysTrue(n.R)
		case opcode.EQ:
			return equalLiterals(literal(n.L), literal(n.R))
		}
	case ast.ValueExpr:
		value, ok := n.GetValue().(int64)
		return ok && value != 0
	}
	return false
}
