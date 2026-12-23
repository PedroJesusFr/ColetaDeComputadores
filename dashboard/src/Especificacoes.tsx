import { useState, type ReactNode } from 'react'
import type { Inventario } from './App'
import Icone from './Icone'
import './Especificacoes.css'

const numero = new Intl.NumberFormat('pt-BR', { maximumFractionDigits: 2 })
function texto(valor: string | number | null | undefined) {
  return valor === null || valor === undefined || (typeof valor === 'string' && !valor.trim()) ? 'Não informado' : String(valor)
}
function gb(valor: number | null | undefined, permiteZero = false) {
  return typeof valor === 'number' && Number.isFinite(valor) && (permiteZero ? valor >= 0 : valor > 0) ? `${numero.format(valor)} GB` : 'Não informado'
}
function tipoMemoria(codigo: number) {
  const nomes: Record<number, string> = { 20:'DDR', 21:'DDR2', 22:'DDR2 FB-DIMM', 24:'DDR3', 26:'DDR4', 34:'DDR5' }
  return nomes[codigo] || (codigo > 1 ? `SMBIOS ${codigo}` : 'Tipo não informado')
}
function CampoSpec({ nome, valor }: { nome: string; valor: string | number | null | undefined }) {
  return <div><dt>{nome}</dt><dd>{texto(valor)}</dd></div>
}
function Bloco({ id, titulo, nota, icone, children, amplo = false }: {
  id: string; titulo: string; nota: string; icone: 'computador' | 'chip' | 'memoria' | 'disco' | 'servidor' | 'rede'; children: ReactNode; amplo?: boolean
}) {
  return <section id={id} className={`spec-bloco${amplo ? ' spec-amplo' : ''}`} aria-labelledby={`${id}-titulo`}>
    <header className="spec-cabecalho"><span className="spec-icone"><Icone nome={icone} /></span><div><h2 id={`${id}-titulo`}>{titulo}</h2><p>{nota}</p></div></header>
    {children}
  </section>
}

export function ResumoHardware({ dados, data }: { dados: Inventario; data: string }) {
  const cpus = dados.processadores ?? []
  return <section className="spec-resumo" aria-label="Resumo das especificações">
    <div><Icone nome="chip" /><span>Processador</span><strong>{cpus.map(c => c.modelo).filter(Boolean).join(' · ') || 'Não informado'}</strong><small>{cpus.length ? `${cpus.length} ${cpus.length === 1 ? 'processador detectado' : 'processadores detectados'}` : 'Sem dados da coleta'}</small></div>
    <div><Icone nome="memoria" /><span>Memória instalada</span><strong>{gb(dados.memoria?.totalGB)}</strong><small>{dados.memoria?.modulos?.length ?? 0} módulos detectados</small></div>
    <div><Icone nome="disco" /><span>Discos físicos</span><strong>{dados.discos?.length ?? 0} <small>{dados.discos?.length === 1 ? 'disco' : 'discos'}</small></strong><small>Modelos e capacidades abaixo</small></div>
    <div><Icone nome="relogio" /><span>Última coleta</span><strong>{data}</strong><small>Informações recebidas do agente</small></div>
  </section>
}

export default function Especificacoes({ dados }: { dados: Inventario }) {
  const [mensagem, setMensagem] = useState('')
  const discos = dados.discos ?? []
  const unidades = dados.unidades ?? []
  const modulos = dados.memoria?.modulos ?? []
  const adaptadores = dados.rede?.adaptadores ?? []
  async function copiar() {
    const resumo = [`Computador: ${dados.computador.nome}`, `Fabricante / modelo: ${texto(dados.computador.fabricante)} / ${texto(dados.computador.modelo)}`,
      `Sistema: ${texto(dados.sistema.nome)} · ${texto(dados.sistema.arquitetura)}`, `Processador: ${(dados.processadores ?? []).map(c => c.modelo).join(' / ') || 'Não informado'}`,
      `Memória: ${gb(dados.memoria?.totalGB)}`, ...discos.map(d => `Disco: ${texto(d.modelo)} · ${gb(d.tamanhoGB)} · ${texto(d.interface)}`),
      ...unidades.map(u => `Unidade ${u.letra}: ${gb(u.livreGB, true)} livres de ${gb(u.totalGB)}`),
      ...adaptadores.map(a => `Rede ${a.nome}: ${[...(a.ipv4 ?? []), ...(a.ipv6 ?? [])].join(', ')}${a.mac ? ` · MAC ${a.mac}` : ''}`)].join('\n')
    try { await navigator.clipboard.writeText(resumo); setMensagem('Resumo copiado.') }
    catch { setMensagem('Não foi possível copiar. Verifique a permissão de área de transferência do navegador.') }
  }
  return <div className="especificacoes">
    <div className="spec-toolbar"><nav aria-label="Seções das especificações"><a href="#spec-processador">Processador</a><a href="#spec-memoria">Memória</a><a href="#spec-armazenamento">Armazenamento</a><a href="#spec-rede">Rede e IPs</a><a href="#spec-identificacao">Identificação</a></nav><button className="botao-secundario" onClick={() => void copiar()}><Icone nome="copiar" />Copiar resumo</button></div>
    <p className="spec-mensagem" role="status">{mensagem}</p>
    <div className="spec-grid">
      <Bloco id="spec-processador" titulo="Processador" nota="Modelo e capacidade de processamento" icone="chip">
        {dados.processadores?.length ? dados.processadores.map((cpu, i) => <div className="spec-componente" key={i}><span className="spec-etiqueta">CPU {i + 1}</span><h3>{texto(cpu.modelo)}</h3><div className="spec-metricas"><div><strong>{cpu.nucleos > 0 ? cpu.nucleos : '—'}</strong><span>Núcleos</span></div><div><strong>{cpu.threads > 0 ? cpu.threads : '—'}</strong><span>Threads</span></div></div></div>) : <p className="spec-ausente">O agente não informou o processador.</p>}
      </Bloco>
      <Bloco id="spec-memoria" titulo="Memória RAM" nota="Capacidade instalada e módulos detectados" icone="memoria">
        <div className="spec-memoria-total"><strong>{gb(dados.memoria?.totalGB)}</strong><span>{modulos.length} módulos detectados</span></div>
        <div className="spec-modulos">{modulos.map((m, i) => <div className="spec-modulo" key={i}><div><span>Módulo {i + 1}</span><strong>{gb(m.capacidadeGB)}</strong></div><dl className="spec-dados"><CampoSpec nome="Tipo" valor={tipoMemoria(m.tipoSMBIOS)} /><CampoSpec nome="Fabricante" valor={m.fabricante} /><CampoSpec nome="Velocidade informada" valor={m.velocidadeMHz > 0 ? `${numero.format(m.velocidadeMHz)} MHz` : null} /></dl></div>)}</div>
        {!modulos.length && <p className="spec-ausente">Sem informações individuais dos módulos.</p>}
      </Bloco>
      <Bloco id="spec-armazenamento" titulo="Armazenamento" nota="Discos físicos e ocupação das unidades do Windows" icone="disco" amplo>
        <div className="spec-armazenamento-grid"><div><h3 className="spec-subtitulo">Discos físicos <span>{discos.length}</span></h3>
          {discos.map((disco, i) => <article className="spec-disco" key={i}><div className="spec-disco-topo"><span className="spec-etiqueta">Disco {i + 1}</span>{/USB/i.test(`${disco.interface} ${disco.modelo}`) && <span className="spec-usb">USB detectado</span>}</div><h4>{texto(disco.modelo)}</h4><div className="spec-capacidade">{gb(disco.tamanhoGB)}</div><dl className="spec-dados"><CampoSpec nome="Interface" valor={disco.interface} /></dl>{disco.serial && <details className="spec-identificadores"><summary>Número de série</summary><p>{disco.serial}</p></details>}</article>)}
          {!discos.length && <p className="spec-ausente">Nenhum disco físico informado na coleta.</p>}
        </div><div><h3 className="spec-subtitulo">Unidades e espaço livre <span>{unidades.length}</span></h3>
          {unidades.map((u, i) => {
            const valido = Number.isFinite(u.totalGB) && u.totalGB > 0 && Number.isFinite(u.livreGB) && u.livreGB >= 0 && u.livreGB <= u.totalGB
            const percentual = valido ? Math.min(100, Math.max(0, (1 - u.livreGB / u.totalGB) * 100)) : 0
            return <article className={`spec-unidade${valido && percentual >= 90 ? ' spec-cheia' : ''}`} key={`${u.letra}-${i}`}><div className="spec-unidade-topo"><strong><Icone nome="disco" />{texto(u.letra)}</strong><span>{valido ? `${numero.format(percentual)}% utilizado` : 'Ocupação não informada'}</span></div>
              {valido && <div className="spec-barra" role="progressbar" aria-label={`Espaço utilizado na unidade ${u.letra}`} aria-valuenow={Math.round(percentual)} aria-valuemin={0} aria-valuemax={100}><span style={{ width: `${percentual}%` }} /></div>}
              <div className="spec-espaco"><strong>{gb(u.livreGB, true)} livres</strong><span>de {gb(u.totalGB)}</span></div>{valido && percentual >= 90 && <p className="spec-alerta"><Icone nome="alerta" />Até 10% de espaço livre.</p>}</article>
          })}
          {!unidades.length && <p className="spec-ausente">Nenhuma unidade informada na coleta.</p>}
          <p className="spec-nota">Discos e unidades são informações distintas; a coleta não identifica a correspondência entre eles.</p>
        </div></div>
      </Bloco>
      <Bloco id="spec-rede" titulo="Rede e endereços IP" nota="Adaptadores ativos no momento da última coleta" icone="rede" amplo>
        {!dados.rede ? <p className="spec-ausente">Esta coleta ainda não contém informações de rede. Atualize o coletor pela aba Agentes e solicite uma nova coleta.</p>
          : dados.rede.estado === 'indisponivel' ? <p className="spec-ausente">O agente não conseguiu consultar a rede nesta coleta.</p>
          : <>{dados.rede.estado === 'parcial' && <p className="spec-alerta">Alguns adaptadores não puderam ser consultados.</p>}
            <div className="spec-adaptadores">{adaptadores.map((a, i) => <article className="spec-adaptador" key={`${a.nome}-${i}`}>
              <div className="spec-adaptador-topo"><h3>{texto(a.nome)}</h3><span>{({Ethernet:'Ethernet',Wireless80211:'Wi-Fi',Ppp:'PPP',Tunnel:'Túnel',GigabitEthernet:'Ethernet'} as Record<string,string>)[a.tipo] || texto(a.tipo)}</span></div>
              <p className="spec-nota">{texto(a.descricao)}</p><dl className="spec-dados"><CampoSpec nome="IPv4" valor={a.ipv4?.length ? a.ipv4.join(' · ') : 'Não informado'} /><CampoSpec nome="MAC" valor={a.mac} /></dl>
              {!!a.ipv6?.length && <details className="spec-identificadores"><summary>Endereços IPv6 ({a.ipv6.length})</summary>{a.ipv6.map(ip => <p key={ip}>{ip}</p>)}</details>}
            </article>)}</div>
            {!adaptadores.length && <p className="spec-ausente">Nenhum adaptador ativo com endereço IP foi informado.</p>}</>}
        <p className="spec-nota">Endereços registrados na última coleta. IPs podem mudar por DHCP, Wi-Fi ou VPN. O MAC é o informado pelo sistema e pode ser virtual ou aleatório.</p>
      </Bloco>
      <Bloco id="spec-identificacao" titulo="Computador e sistema" nota="Identificação do equipamento e versão do Windows" icone="computador">
        <dl className="spec-dados"><CampoSpec nome="Nome na rede" valor={dados.computador.nome} /><CampoSpec nome="Domínio / grupo" valor={dados.computador.dominio} /><CampoSpec nome="Fabricante" valor={dados.computador.fabricante} /><CampoSpec nome="Modelo" valor={dados.computador.modelo} /><CampoSpec nome="Sistema operacional" valor={dados.sistema.nome} /><CampoSpec nome="Versão" valor={dados.sistema.versao} /><CampoSpec nome="Arquitetura" valor={dados.sistema.arquitetura} /></dl>
      </Bloco>
      <Bloco id="spec-firmware" titulo="Placa-mãe e BIOS" nota="Componentes de identificação e firmware" icone="servidor">
        <dl className="spec-dados"><CampoSpec nome="Fabricante da placa-mãe" valor={dados.placaMae?.fabricante} /><CampoSpec nome="Modelo da placa-mãe" valor={dados.placaMae?.modelo} /><CampoSpec nome="Versão da BIOS" valor={dados.bios?.versao} /></dl>
        {dados.bios?.serial && <details className="spec-identificadores"><summary>Número de série informado pela BIOS</summary><p>{dados.bios.serial}</p></details>}
      </Bloco>
    </div>
  </div>
}
