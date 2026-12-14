-- Configuração de SLA (em dias após Acionamento do Cliente) para preenchimento
-- automático de datas previstas apenas em novos sites.
CREATE TABLE IF NOT EXISTS public.sla_rollout_config (
  chave TEXT PRIMARY KEY,
  dias INTEGER NULL,
  atualizado_em TEXT
);

ALTER TABLE public.sites
  ADD COLUMN IF NOT EXISTS sla_auto_elegivel INTEGER NOT NULL DEFAULT 0;

REVOKE ALL ON TABLE public.sla_rollout_config FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE public.sla_rollout_config TO vortech_app;
ALTER TABLE public.sla_rollout_config ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sla_rollout_config FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS sla_rollout_config_select ON public.sla_rollout_config;
DROP POLICY IF EXISTS sla_rollout_config_insert ON public.sla_rollout_config;
DROP POLICY IF EXISTS sla_rollout_config_update ON public.sla_rollout_config;
DROP POLICY IF EXISTS sla_rollout_config_delete ON public.sla_rollout_config;

CREATE POLICY sla_rollout_config_select ON public.sla_rollout_config
  FOR SELECT TO vortech_app USING (privado.liberado_leitura());
CREATE POLICY sla_rollout_config_insert ON public.sla_rollout_config
  FOR INSERT TO vortech_app WITH CHECK (privado.liberado_gravacao());
CREATE POLICY sla_rollout_config_update ON public.sla_rollout_config
  FOR UPDATE TO vortech_app USING (privado.liberado_gravacao()) WITH CHECK (privado.liberado_gravacao());
CREATE POLICY sla_rollout_config_delete ON public.sla_rollout_config
  FOR DELETE TO vortech_app USING (privado.liberado_gravacao());
