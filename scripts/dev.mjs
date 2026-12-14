#!/usr/bin/env node
/**
 * Sobe o Flask localmente.
 * Padrão: usa .env.local (Supabase) — ambiente de teste antes da produção.
 * --sqlite: ignora SUPABASE_DB_URL e usa data/vortech.db
 * --check: só valida o ambiente e sai
 */
import { spawn, spawnSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const raiz = join(dirname(fileURLToPath(import.meta.url)), "..");
const args = new Set(process.argv.slice(2));
const soCheck = args.has("--check");
const forcarSqlite = args.has("--sqlite");

const OBRIGATORIAS = [
  "SUPABASE_URL",
  "SUPABASE_PUBLISHABLE_KEY",
  "SUPABASE_SERVICE_ROLE_KEY",
  "SUPABASE_DB_URL",
  "SUPABASE_PROJECT_ID",
  "VORTECH_SECRET",
];

function carregarEnvLocal() {
  const arquivo = join(raiz, ".env.local");
  if (!existsSync(arquivo)) {
    return { arquivo, valores: {} };
  }
  const valores = {};
  for (const linha of readFileSync(arquivo, "utf8").split(/\r?\n/)) {
    const texto = linha.trim();
    if (!texto || texto.startsWith("#") || !texto.includes("=")) continue;
    const i = texto.indexOf("=");
    const chave = texto.slice(0, i).trim();
    let valor = texto.slice(i + 1).trim();
    if (
      (valor.startsWith('"') && valor.endsWith('"')) ||
      (valor.startsWith("'") && valor.endsWith("'"))
    ) {
      valor = valor.slice(1, -1);
    }
    if (chave) valores[chave] = valor;
  }
  return { arquivo, valores };
}

function comandoExiste(cmd, argv = ["--version"]) {
  const r = spawnSync(cmd, argv, {
    encoding: "utf8",
    windowsHide: true,
    shell: false,
  });
  return !r.error && r.status === 0;
}

function pythonCmd() {
  const candidatos = [
    { cmd: "python", argv: [] },
    { cmd: "python3", argv: [] },
    { cmd: "py", argv: ["-3"] },
  ];
  for (const item of candidatos) {
    if (comandoExiste(item.cmd, [...item.argv, "--version"])) return item;
  }
  return null;
}

function main() {
  const { arquivo, valores } = carregarEnvLocal();
  const env = {
    ...process.env,
    ...valores,
    PYTHONUNBUFFERED: "1",
    PYTHONIOENCODING: "utf-8",
  };

  if (forcarSqlite) {
    delete env.SUPABASE_DB_URL;
    console.log("Modo SQLite local (data/vortech.db). Supabase desligado neste processo.");
  } else {
    if (!existsSync(arquivo)) {
      console.error("Falta .env.local na raiz do projeto.");
      console.error("Rode: vercel link && vercel env pull .env.local");
      process.exit(1);
    }
    const faltando = OBRIGATORIAS.filter((nome) => !(env[nome] || "").trim());
    if (faltando.length) {
      console.error("Configuração incompleta em .env.local. Faltam:");
      for (const nome of faltando) console.error(`  - ${nome}`);
      process.exit(1);
    }
    console.log("Modo teste com Supabase (.env.local).");
    console.log(`Projeto: ${env.SUPABASE_PROJECT_ID}`);
    console.log("URL local: http://127.0.0.1:5057");
  }

  const py = pythonCmd();
  if (!py) {
    console.error("Python 3 não encontrado no PATH (python / python3 / py).");
    process.exit(1);
  }

  if (soCheck) {
    console.log(`Python OK: ${py.cmd} ${py.argv.join(" ")}`.trim());
    console.log("Ambiente OK.");
    process.exit(0);
  }

  const filho = spawn(py.cmd, [...py.argv, "app.py"], {
    cwd: raiz,
    env,
    stdio: "inherit",
    shell: false,
    windowsHide: true,
  });

  filho.on("error", (err) => {
    console.error("Não consegui iniciar o Python:", err.message);
    process.exit(1);
  });

  filho.on("exit", (code, signal) => {
    if (signal) process.exit(1);
    process.exit(code ?? 0);
  });
}

main();
