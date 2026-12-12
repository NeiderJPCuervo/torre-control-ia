/** Barra de progreso en SVG: el ancho va como atributo, así la CSP no necesita estilos en línea. */
export function Barra({ fraccion, clase = "", etiqueta }: { fraccion: number; clase?: string; etiqueta: string }) {
  const ancho = Math.max(0, Math.min(1, fraccion)) * 100;
  return (
    <svg className={`barra ${clase}`} role="img" aria-label={etiqueta} preserveAspectRatio="none">
      <rect className="barra-fondo" width="100%" height="100%" rx="5" />
      {ancho > 0 && <rect className="barra-relleno" width={`${ancho}%`} height="100%" rx="5" />}
    </svg>
  );
}
