// AST-based deprecated-API detection using the TypeScript Compiler API.
// Usage: node scan.mjs <repoDir>   -> prints JSON array of matches to stdout.
// Deterministic; parses only (no type-checking), never executes repo code.
import ts from "typescript";
import fs from "node:fs";
import path from "node:path";

const SKIP = new Set(["node_modules", "dist", ".angular", ".git", "coverage"]);

function* walk(dir) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    if (SKIP.has(e.name)) continue;
    const p = path.join(dir, e.name);
    if (e.isDirectory()) yield* walk(p);
    else if (e.name.endsWith(".ts") && !e.name.endsWith(".d.ts")) yield p;
  }
}

const GUARDS = new Set(["CanActivate", "CanActivateChild", "CanDeactivate", "CanLoad"]);
const DEEP_RXJS = /^rxjs\/(Rx$|operator\/|add\/)/;

function scanFile(file, root, out) {
  const text = fs.readFileSync(file, "utf8");
  const sf = ts.createSourceFile(file, text, ts.ScriptTarget.Latest, true);
  const lines = text.split(/\r?\n/);
  const rel = path.relative(root, file).split(path.sep).join("/");

  const hit = (ruleId, node) => {
    const { line } = sf.getLineAndCharacterOfPosition(node.getStart(sf));
    out.push({ rule_id: ruleId, file: rel, line: line + 1, snippet: (lines[line] ?? "").trim().slice(0, 200) });
  };

  const visit = (node) => {
    // import ... from 'x' / import 'x'
    if (ts.isImportDeclaration(node) && ts.isStringLiteral(node.moduleSpecifier)) {
      const spec = node.moduleSpecifier.text;
      if (DEEP_RXJS.test(spec)) hit("rx-deep-imports", node);
      if (spec === "protractor") hit("ng-protractor-import", node);
      const nb = node.importClause?.namedBindings;
      if (nb && ts.isNamedImports(nb)) {
        for (const el of nb.elements) {
          if ((el.propertyName ?? el.name).text === "HttpClientModule") hit("ng-http-module", el);
        }
      }
    }
    // entryComponents: [...]
    if (ts.isPropertyAssignment(node) && node.name.getText(sf) === "entryComponents") {
      hit("ng-entrycomponents", node);
    }
    // ModuleWithProviders used without a type argument
    if (ts.isTypeReferenceNode(node) && node.typeName.getText(sf) === "ModuleWithProviders" && !node.typeArguments) {
      hit("ng-modulewithproviders-generic", node);
    }
    // class X implements CanActivate ...
    if (ts.isClassDeclaration(node)) {
      for (const h of node.heritageClauses ?? []) {
        if (h.token !== ts.SyntaxKind.ImplementsKeyword) continue;
        for (const t of h.types) {
          if (GUARDS.has(t.expression.getText(sf))) hit("ng-guard-classes", t);
        }
      }
    }
    if (ts.isCallExpression(node) && ts.isPropertyAccessExpression(node.expression)) {
      const method = node.expression.name.text;
      const target = node.expression.expression.getText(sf);
      if (method === "toPromise" && node.arguments.length === 0) hit("rx-to-promise", node);
      if (method === "get" && target === "TestBed") hit("ng-testbed-get", node);
      // subscribe(next, error[, complete]) -- not the observer-object form
      if (method === "subscribe" && node.arguments.length >= 2) hit("rx-subscribe-multi-arg", node);
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
}

const root = path.resolve(process.argv[2] ?? ".");
const out = [];
for (const f of walk(root)) {
  try { scanFile(f, root, out); } catch (e) { process.stderr.write(`skip ${f}: ${e.message}\n`); }
}
process.stdout.write(JSON.stringify(out));
