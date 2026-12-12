/** Línea de los últimos 30 minutos. Los huecos (sin datos) cortan la línea. */
/** El color sale de la clase (currentColor), así no hace falta un style en línea. */
export function Minigrafica({ valores, clase = "" }: { valores: (number | null)[]; clase?: string }) {
  const ancho = 120;
  const alto = 28;
  const numeros = valores.filter((v): v is number => v !== null);
  if (numeros.length < 2) return <div className="minigrafica minigrafica-vacia" aria-hidden="true" />;

  const minimo = Math.min(...numeros, 0);
  const maximo = Math.max(...numeros);
  const rango = maximo - minimo || 1;
  const x = (i: number) => (i * ancho) / (valores.length - 1);
  const y = (v: number) => alto - 2 - ((v - minimo) / rango) * (alto - 4);

  const tramos: string[] = [];
  let actual: string[] = [];
  valores.forEach((v, i) => {
    if (v === null) {
      if (actual.length) tramos.push(actual.join(" "));
      actual = [];
    } else {
      actual.push(`${x(i).toFixed(1)},${y(v).toFixed(1)}`);
    }
  });
  if (actual.length) tramos.push(actual.join(" "));

  return (
    <svg className={`minigrafica ${clase}`} viewBox={`0 0 ${ancho} ${alto}`} preserveAspectRatio="none" aria-hidden="true">
      {tramos.map((puntos) => (
        <polyline key={puntos} points={puntos} fill="none" stroke="currentColor" strokeWidth="1.6" vectorEffect="non-scaling-stroke" />
      ))}
    </svg>
  );
}
