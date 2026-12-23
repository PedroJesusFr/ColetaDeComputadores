import type { CSSProperties } from 'react'

const caminhos = {
  computador: 'M3 4h18v12H3z M8 20h8 M12 16v4',
  grade: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
  atualizar: 'M20 7v5h-5 M4 17v-5h5 M6.1 6.1A8 8 0 0 1 20 12 M4 12a8 8 0 0 0 13.9 5.9',
  busca: 'M21 21l-5-5 M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
  seta: 'M5 12h14 M13 6l6 6-6 6',
  voltar: 'M19 12H5 M11 6l-6 6 6 6',
  verificar: 'M20 6L9 17l-5-5',
  relogio: 'M12 8v4l3 2 M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0',
  alerta: 'M12 3L2 21h20L12 3z M12 9v5 M12 17v1',
  servidor: 'M3 3h18v7H3z M3 14h18v7H3z M7 6v1 M7 17v1',
  filtro: 'M4 7h16 M7 12h10 M10 17h4',
  chip: 'M6 6h12v12H6z M9 9h6v6H9z M9 2v4 M15 2v4 M9 18v4 M15 18v4 M2 9h4 M2 15h4 M18 9h4 M18 15h4',
  memoria: 'M3 6h18v11H3z M7 9v5 M12 9v5 M17 9v5 M6 17v3 M10 17v3 M14 17v3 M18 17v3',
  disco: 'M5 3h14l2 5v13H3V8z M3 15h18 M7 18h.01 M11 18h.01 M5 3v8h14V3',
  copiar: 'M9 9h12v12H9z M5 15H3V3h12v2',
  rede: 'M9 2h6v6H9z M3 16h6v6H3z M15 16h6v6h-6z M12 8v4 M6 16v-4h12v4',
} as const

export default function Icone({ nome, className = '', style }: {
  nome: keyof typeof caminhos; className?: string; style?: CSSProperties
}) {
  return <svg className={`icone ${className}`} style={style} width="20" height="20" viewBox="0 0 24 24" fill="none"
    stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={caminhos[nome]} />
  </svg>
}
