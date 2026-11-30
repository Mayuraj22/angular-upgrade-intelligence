import { CanActivate } from '@angular/router';
import { ModuleWithProviders } from '@angular/core';
const msg = "call .toPromise() here"; // string literal must NOT match under AST
export class AuthGuard implements CanActivate { canActivate() { return true; } }
export function f(): ModuleWithProviders { return null as any; }
export function g(o: any) { o.subscribe(a => a, e => e); }
