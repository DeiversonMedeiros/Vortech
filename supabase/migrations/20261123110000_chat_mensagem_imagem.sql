-- Imagem colada no chat (caminho relativo no Storage / data).

ALTER TABLE public.chat_mensagem
  ADD COLUMN IF NOT EXISTS imagem text NOT NULL DEFAULT '';
