"""Regressões específicas do destino e filtros do Pará."""
import datetime as dt
from pathlib import Path
import pytest
import yaml
from plantao_pa import coletar, renderizar, simulacao


def test_cadastro_ce_e_filtro_inmet(monkeypatch):
    places = coletar.locais()
    assert len(places) == 144
    assert all(str(p['ibge']).startswith('15') for p in places)
    requested = []
    class Response:
        def json(self):
            return {'hoje':[{'id':1,'municipios':'Vitória - ES (3205309)'},
                            {'id':2,'municipios':'Belém - PA (1501402)'}], 'futuro':[]}
        content=b'<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2"><status>Test</status></alert>'
    def get(url,params=None):
        requested.append(url)
        return Response()
    monkeypatch.setattr(coletar,'obter',get)
    coletar.avisos_inmet(dt.datetime.now(dt.timezone.utc))
    assert any(u.endswith('/2') for u in requested)
    assert not any(u.endswith('/1') for u in requested)


def test_legenda_alerta_ce_sem_hashtags(tmp_path,monkeypatch):
    monkeypatch.setattr(renderizar,'OUT',tmp_path)
    script=renderizar.roteiro(simulacao.consulta_simulada())
    assert '@previsaopara' in script['legenda']
    assert '#' not in script['legenda']
    assert script['simulacao'] is True


def test_identidade_e_historia_isoladas():
    config=yaml.safe_load(Path('config/estado.yaml').read_text())
    assert config['handle']=='previsaopara'
    assert config['uf']=='PA'
    assert not any(config['hashtags'].values())
    assert config['duracao_max_s']==120


@pytest.fixture
def canal(monkeypatch):
    """Configuração real do Pará (a bateria do motor usa a de referência)."""
    from src.previsao import estado
    monkeypatch.setenv('PREVISAO_CONFIG_DIR',str(Path('config').resolve()))
    estado.limpar_cache();yield estado;estado.limpar_cache()


def test_oeiras_no_marajo_e_mojui_no_baixo_amazonas():
    config=yaml.safe_load(Path('config/estado.yaml').read_text())
    onde={i:r['rotulo'] for r in config['regioes'] for i in r['ids']}
    assert onde['oeiras_do_para']=='Marajó'          # Decreto 2.129/2022
    assert onde['mojui_dos_campos']=='Baixo Amazonas'
    assert len(onde)==144


def test_rodizio_passa_por_todos_os_municipios(canal):
    from src.previsao import rodizio
    estado=canal;config=estado.carregar()
    regioes={r[0]:r for r in estado.regioes(todas=True)}
    reg={'municipios':{}}
    for n in range(60):
        d=dt.date(2027,1,1)+dt.timedelta(days=n)
        for turno in ('manha','noite'):
            quadro=[regioes[r] for r in config['quadro_por_turno'][turno]]
            for mid in rodizio.escolher(quadro,d,turno,reg).values():
                reg['municipios'][mid]={'ultima':d.isoformat()}
    assert len(reg['municipios'])==144


def _bloco(data,**cidades):
    return {'date':data,'locations':[dict(id=k,name=n,**v) for k,(n,v) in cidades.items()]}


def test_peculiaridade_so_entra_com_dado_que_sustenta(canal):
    from src.previsao.editorial.peculiaridades import escolher
    seco=_bloco('2027-02-10',belem=('Belém',dict(rain_mm=0,max_c=31)))
    assert escolher(seco) is None
    chuva=_bloco('2027-02-10',maraba=('Marabá',dict(rain_mm=30,max_c=30)))
    achadas={escolher(dict(chuva,date=f'2027-02-{d:02d}'))['id'] for d in range(1,20)}
    assert achadas=={'maraba_rios','inverno_amazonico'}
    agosto=_bloco('2027-08-10',redencao=('Redenção',dict(rain_mm=0,max_c=37)))
    assert escolher(agosto)['id'] in {'araguaia_seca','verao_amazonico'}
    sem_dado=_bloco('2027-08-10',redencao=('Redenção',dict(rain_mm=None,max_c=37)))
    assert escolher(sem_dado)['id']=='verao_amazonico'


def test_chuva_da_tarde_exige_pico_a_tarde(canal):
    from src.previsao.editorial.peculiaridades import _cidade,carregar
    regra=next(r for r in carregar() if r['id']=='tarde_belem')
    def belem(h): return [dict(id='belem',name='Belém',rain_mm=9,hourly=[{'time':f'2027-07-01T{h:02d}:00','precipitation':6}])]
    assert _cidade(regra,belem(15)) and not _cidade(regra,belem(3))


def test_frase_regional_tambem_no_formato_contraste(canal):
    """O piloto de 26/12/2026 saiu em chove_onde, sem a frase do Pará."""
    from src.previsao.editorial.peculiaridades import incluir,linha_legenda
    snap={'forecast':{'today':_bloco('2027-02-10',maraba=('Marabá',dict(rain_mm=30,max_c=30)))}}
    b=[dict(tipo='nenhum',fala='a'),dict(tipo='resumo',fala='b',dados={}),dict(tipo='cta',fala='c')]
    novo=incluir(b,snap,'chove_onde')
    assert [x['tipo'] for x in novo]==['nenhum','nenhum','resumo','cta']
    assert novo[1]['legenda'] in linha_legenda(snap,'chove_onde')
    assert incluir(novo,snap,'chove_onde')==novo      # não repete
    assert incluir(b,snap,'fim_de_semana')==b


def test_seca_tem_e_fechado_so_na_voz(canal):
    from src.previsao.editorial.peculiaridades import batida_regional
    b=[batida_regional(_bloco(f'2027-08-{d:02d}',redencao=('Redenção',dict(rain_mm=0,max_c=37))),False) for d in range(1,9)]
    alvo=[x for x in b if x['dados']['regional']=='araguaia_seca']
    assert alvo and all('sêca' in x['fala'] and 'da seca' in x['legenda'] for x in alvo)
