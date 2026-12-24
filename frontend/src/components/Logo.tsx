/** Emblème de l'association (fourni par Rézal, 2026-12-24), en masque : il prend la couleur du
 *  texte, clair sur le bleu nuit et foncé sur le bouton bleu clair. */
export default function Logo({ size = 32 }: { size?: number }) {
  return <span className="rezal-logo" style={{ width: size, height: size }} aria-hidden="true" />;
}
