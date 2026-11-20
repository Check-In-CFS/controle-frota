-- Estoque: entrada de mercadoria pela nota, retirada e histórico (aplicado em 19/11/2026)
alter table public.notas_fiscais_itens
  add column if not exists quantidade_recebida numeric not null default 0 check (quantidade_recebida >= 0);

create table if not exists public.estoque_movimentos (
  id serial primary key,
  produto_id integer not null references public.produtos(id),
  tipo text not null check (tipo in ('entrada', 'retirada', 'ajuste')),
  quantidade numeric not null check (quantidade <> 0),
  nota_fiscal_id integer references public.notas_fiscais(id) on delete set null,
  nota_item_id integer references public.notas_fiscais_itens(id) on delete set null,
  manutencao_id integer references public.manutencoes(id) on delete set null,
  maquina_id integer references public.maquinas(id) on delete set null,
  usuario_id integer,
  usuario_nome varchar not null,
  observacao text,
  created_at timestamptz not null default now()
);
create index if not exists estoque_movimentos_produto_idx on public.estoque_movimentos (produto_id, created_at desc);
alter table public.estoque_movimentos enable row level security;

create or replace function public.ajustar_estoque(p_produto_id integer, p_delta numeric)
returns numeric
language plpgsql
set search_path = public
as $$
declare novo numeric;
begin
  update public.produtos set estoque_atual = estoque_atual + p_delta
   where id = p_produto_id
   returning estoque_atual into novo;
  if not found then
    raise exception 'produto_nao_encontrado';
  end if;
  return novo;
end;
$$;
revoke execute on function public.ajustar_estoque(integer, numeric) from public, anon, authenticated;
