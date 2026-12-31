"use client";

import Link from "next/link";

import { SiteHeader } from "@/components/SiteHeader";
import { useAuth } from "@/lib/auth";
import { dictionaries } from "@/lib/i18n";

export default function HomePage() {
  const { locale, user } = useAuth();
  const isAm = locale === "am";
  const t = dictionaries[locale];

  const hubCards = [
    {
      href: "/experiences",
      title: isAm ? "የልምድ ማከማቻ" : "Experience Bank",
      body: isAm
        ? "ከቀድሞ ተማሪዎች የጥናት እና የፈተና ምክሮች።"
        : "Senior tips on exams, labs, and capstone projects organized by course.",
      cta: isAm ? "ክፈት →" : "Explore →",
    },
    {
      href: "/resources",
      title: isAm ? "የኮርስ መርጃዎች" : "Course Resources",
      body: isAm
        ? "በሰራተኞች የተረጋገጡ ፈተናዎች እና ማኑዋሎች።"
        : "Verified past exams, lab manuals, syllabi, and versioned study notes.",
      cta: isAm ? "ክፈት →" : "Browse →",
    },
    {
      href: "/forms",
      title: isAm ? "መመሪያ ቅጾች" : "Guided Forms & QR",
      body: isAm
        ? "በQR ኮድ የሚረጋገጡ ቅጾች።"
        : "Standardized Add/Drop and Clearance slips with instant QR verification.",
      cta: isAm ? "ክፈት →" : "Prepare →",
    },
    {
      href: "/deadlines",
      title: isAm ? "ቀነ-ገደቦች" : "Academic Deadlines",
      body: isAm
        ? "የውስጥ እና የቴሌግራም ማስታወሻዎች።"
        : "Registration, Add/Drop, and exam dates with in-app and Telegram reminders.",
      cta: isAm ? "ክፈት →" : "View dates →",
    },
    {
      href: "/planner",
      title: isAm ? "ቅድመ-ሁኔታ እቅድ" : "Prerequisite Planner",
      body: isAm
        ? "የኮርስ ትስስር እና የመጣል ማስጠንቀቂያ።"
        : "Tiered prerequisite map with missing-course checks and drop impact alerts.",
      cta: isAm ? "ክፈት →" : "Plan semester →",
    },
    {
      href: "/notices",
      title: isAm ? "ይፋዊ ማስታወቂያዎች" : "Official Notices",
      body: isAm
        ? "በክፍሉ የተሰኩ ወቅታዊ መመሪያዎች።"
        : "Pinned procedural announcements and guides maintained by AAU staff.",
      cta: isAm ? "ክፈት →" : "Read notices →",
    },
  ];

  const footerLinks = [
    {
      title: isAm ? "መድረክ" : "Forum",
      items: [
        { label: isAm ? "ጥያቄዎች" : "Questions", href: "/questions" },
        { label: isAm ? "ጥያቄ ጠይቅ" : "Ask a question", href: "/questions/ask" },
        { label: isAm ? "ማስታወቂያዎች" : "Official Notices", href: "/notices" },
        { label: isAm ? "የልምድ ማከማቻ" : "Experience Bank", href: "/experiences" },
      ],
    },
    {
      title: isAm ? "ትምህርት" : "Academics",
      items: [
        { label: isAm ? "የኮርስ መርጃዎች" : "Course Resources", href: "/resources" },
        { label: isAm ? "መመሪያ ቅጾች" : "Guided Forms", href: "/forms" },
        { label: isAm ? "ቀነ-ገደቦች" : "Deadlines", href: "/deadlines" },
        { label: isAm ? "ቅድመ-ሁኔታዎች" : "Prerequisites", href: "/planner" },
      ],
    },
    {
      title: isAm ? "መለያ" : "Account",
      items: [
        { label: isAm ? "በAAU ኢሜይል ይመዝገቡ" : "Sign up with AAU email", href: "/register" },
        { label: isAm ? "ግባ" : "Sign in", href: "/login" },
        { label: isAm ? "መገለጫ" : "Profile", href: "/profile" },
        { label: isAm ? "ቅንብሮች" : "Settings & Telegram", href: "/settings" },
      ],
    },
  ];

  return (
    <>
      <SiteHeader />

      <main>
        {/* Tile 1: Clean Pure White Hero */}
        <section className="tile tile-light">
          <div className="container">
            <p className="tile-eyebrow">{t.hero.eyebrow}</p>
            <h1 className="tile-hero-title">{t.hero.title}</h1>
            <p className="tile-lead">{t.hero.subtitle}</p>
            <div className="tile-cta-row" style={{ marginBlockEnd: 0 }}>
              <Link href="/questions" className="btn btn-primary">
                {t.hero.primaryCta}
              </Link>
              <Link href={user ? "/questions/ask" : "/register"} className="btn btn-secondary">
                {user
                  ? isAm
                    ? "ጥያቄ ጠይቅ"
                    : "Ask a question"
                  : isAm
                  ? "በAAU ኢሜይል ይመዝገቡ"
                  : "Sign up with AAU email"}
              </Link>
            </div>
          </div>
        </section>

        {/* Tile 2: Dark Tile 1 (#272729) - Verified Guidance */}
        <section className="tile tile-dark-1">
          <div className="container">
            <p className="tile-eyebrow">{t.features.items[0].tag}</p>
            <h2 className="tile-title">{t.features.items[0].title}</h2>
            <p className="tile-lead-airy">{t.features.items[0].body}</p>
            <div className="tile-cta-row" style={{ marginBlockEnd: 0 }}>
              <Link href="/questions" className="btn btn-primary">
                {isAm ? "መልሶችን ይመልከቱ" : "Browse answers"}
              </Link>
              <Link href="/notices" className="text-link-on-dark">
                {isAm ? "ይፋዊ ማስታወቂያዎች ›" : "Official notices ›"}
              </Link>
            </div>
          </div>
        </section>

        {/* Tile 3: Parchment (#f5f5f7) - Bilingual Search */}
        <section className="tile tile-parchment">
          <div className="container">
            <p className="tile-eyebrow">{t.features.items[1].tag}</p>
            <h2 className="tile-title">{t.features.items[1].title}</h2>
            <p className="tile-lead-airy">{t.features.items[1].body}</p>
            <div className="tile-cta-row" style={{ marginBlockEnd: 0 }}>
              <Link href="/questions" className="btn btn-primary">
                {isAm ? "በአማርኛ እና እንግሊዝኛ ፈልግ" : "Search bilingual FAQs"}
              </Link>
              <Link href="/questions/ask" className="btn btn-secondary">
                {isAm ? "ጥያቄ ጠይቅ" : "Ask a question"}
              </Link>
            </div>
          </div>
        </section>

        {/* Tile 4: Dark Tile 2 (#2a2a2c) - Fair Reputation */}
        <section className="tile tile-dark-2">
          <div className="container">
            <p className="tile-eyebrow">{t.features.items[2].tag}</p>
            <h2 className="tile-title">{t.features.items[2].title}</h2>
            <p className="tile-lead-airy">{t.features.items[2].body}</p>
            <div className="tile-cta-row" style={{ marginBlockEnd: 0 }}>
              <Link href="/profile" className="btn btn-primary">
                {isAm ? "የዝና መገለጫ" : "View reputation"}
              </Link>
              <Link href="/hub" className="text-link-on-dark">
                {isAm ? "የካምፓስ ማዕከል ›" : "Open Academic Hub ›"}
              </Link>
            </div>
          </div>
        </section>

        {/* Tile 5: Pure White Utility Card Grid */}
        <section className="tile tile-light">
          <div className="container-wide">
            <p className="tile-eyebrow">{isAm ? "የካምፓስ ማዕከል" : "ACADEMIC HUB"}</p>
            <h2 className="tile-title" style={{ marginBlockEnd: 32 }}>
              {isAm ? "ሁሉም የካምፓስ መሳሪያዎች" : "Everything for the semester."}
            </h2>
            <div className="utility-grid">
              {hubCards.map((card) => (
                <article key={card.href} className="store-utility-card">
                  <div>
                    <h3>{card.title}</h3>
                    <p style={{ marginBlockStart: 8 }}>{card.body}</p>
                  </div>
                  <div>
                    <Link href={card.href} className="text-link-coral">
                      {card.cta}
                    </Link>
                  </div>
                </article>
              ))}
            </div>
          </div>
        </section>
      </main>

      {/* Footer - Parchment #f5f5f7 */}
      <footer className="site-footer">
        <div className="container">
          <div className="footer-grid">
            <div>
              <div className="footer-brand">{t.brand}</div>
              <p className="footer-desc">{t.footer.description}</p>
            </div>
            {footerLinks.map((col) => (
              <div key={col.title}>
                <h3 className="footer-col-title">{col.title}</h3>
                <ul className="footer-list">
                  {col.items.map((item) => (
                    <li key={item.href}>
                      <Link href={item.href} style={{ color: "inherit", textDecoration: "none" }}>
                        {item.label}
                      </Link>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </div>
          <div className="footer-bottom">
            {isAm
              ? "አዲስ አበባ ዩኒቨርሲቲ · የኢንፎርሜሽን ሳይንስ ትምህርት ቤት"
              : "Addis Ababa University · School of Information Science"}
          </div>
        </div>
      </footer>
    </>
  );
}
