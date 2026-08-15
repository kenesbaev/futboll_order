import "@fontsource-variable/manrope";
import "@fontsource-variable/unbounded";
import "../globals.css";

export default function RedirectLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="kaa"><body>{children}</body></html>;
}
