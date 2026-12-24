type Who = { name?: string; display_name?: string; first_name: string; last_name: string; avatar: string | null };

const initials = (w: Who) =>
  (`${w.first_name.slice(0, 1)}${w.last_name.slice(0, 1)}` || (w.display_name ?? w.name ?? "?").slice(0, 1)).toUpperCase();

/** Photo de profil ronde, sinon les initiales. */
export default function Avatar({ who, size = 42 }: { who: Who | null; size?: number }) {
  const style = { width: size, height: size, fontSize: size * 0.4 };
  if (who?.avatar) return <img className="avatar" src={who.avatar} alt="" style={style} />;
  return <span className="avatar" style={style} aria-hidden="true">{who ? initials(who) : "?"}</span>;
}
