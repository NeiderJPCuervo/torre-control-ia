// Íconos de trazo, en línea para no depender de una librería ni de la red.
const trazos = {
  torre: "M12 2v4M8 22l2-14h4l2 14M6 22h12M9 14h6",
  enviar: "M5 12h14M13 6l6 6-6 6",
  nueva: "M12 5v14M5 12h14",
  llave: "M15 7a4 4 0 1 1-3.9 4.9L3 20v-3h3v-3h3l1.1-1.1A4 4 0 0 1 15 7Z",
  externo: "M14 4h6v6M20 4l-9 9M18 14v6H4V6h6",
  traza: "M4 6h10M8 12h12M6 18h8",
} as const;

export function Icono({ nombre, tamano = 18 }: { nombre: keyof typeof trazos; tamano?: number }) {
  return (
    <svg
      width={tamano}
      height={tamano}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={trazos[nombre]} />
      {nombre === "torre" && <circle cx="12" cy="6" r="1.5" />}
    </svg>
  );
}
