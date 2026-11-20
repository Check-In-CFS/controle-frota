-- Cada item da nota pode ser de uma máquina: o custo do item vai inteiro para ela.
-- O que não tem máquina (e frete/impostos/desconto) continua dividido igualmente.
alter table public.notas_fiscais_itens
  add column if not exists maquina_id integer references public.maquinas(id) on delete set null;
create index if not exists notas_fiscais_itens_maquina_idx on public.notas_fiscais_itens (maquina_id);
