package main

import (
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"os"
	"strconv"
)

func main() {
	for _, path := range os.Args[2:] {
		file, err := parser.ParseFile(token.NewFileSet(), path, nil, 0)
		if err != nil {
			os.Exit(2)
		}
		httpNames := map[string]bool{}
		for _, imp := range file.Imports {
			if imp.Path.Value == strconv.Quote("net/http") {
				name := "http"
				if imp.Name != nil {
					name = imp.Name.Name
				}
				httpNames[name] = true
			}
		}
		ast.Inspect(file, func(node ast.Node) bool {
			literal, ok := node.(*ast.CompositeLit)
			if !ok {
				return true
			}
			selector, ok := literal.Type.(*ast.SelectorExpr)
			server := false
			if ok && selector.Sel.Name == "Server" {
				pkg, ok := selector.X.(*ast.Ident)
				server = ok && httpNames[pkg.Name] && pkg.Obj == nil
			}
			if name, ok := literal.Type.(*ast.Ident); ok {
				server = name.Name == "Server" && name.Obj == nil && httpNames["."]
			}
			if !server {
				return true
			}
			for _, element := range literal.Elts {
				if field, ok := element.(*ast.KeyValueExpr); ok {
					if name, ok := field.Key.(*ast.Ident); ok && name.Name == "ReadHeaderTimeout" {
						return true
					}
				}
			}
			fmt.Println(path)
			return true
		})
	}
}
