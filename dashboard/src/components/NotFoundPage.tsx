import { useEffect } from "react";
import { Link } from "react-router-dom";
import "./public-site.css";

export default function NotFoundPage() {
  useEffect(() => {
    document.title = "Page not found | StreamVolt";
    window.scrollTo(0, 0);
    return () => { document.title = "StreamVolt"; };
  }, []);
  return <div className="sv-public">
    <main>
      <section className="sv-public-not-found">
        <Link to="/" aria-label="StreamVolt home"><img src="/streamvolt-logo.png" alt="StreamVolt"/></Link>
        <p className="sv-public-eyebrow">404</p>
        <h1>Page not found</h1>
        <p>The page you're looking for doesn't exist or may have moved.</p>
        <Link to="/" className="sv-public-primary">Back to home</Link>
      </section>
    </main>
  </div>;
}
