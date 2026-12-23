import { PublicShell } from "@resana/ui/app-shell";
import { ProductIcon } from "@resana/ui/product-icon";
import { getTranslations } from "next-intl/server";
import type { CSSProperties, ReactNode } from "react";
import { BRAND_ID } from "@/lib/constants";

export interface Company {
  name?: string | null;
  logo_url?: string | null;
  accent?: string | null;
  welcome?: string | null;
}

const HEX = /^#[0-9a-fA-F]{6}$/;

/**
 * Candidate pages: the hiring company up top (its own colour), one centred column, and a quiet
 * "Moaref · part of Resana" footer. No third-party code, nothing heavier than the form itself.
 */
export async function PublicFrame({ company, children }: { company?: Company | null; children: ReactNode }) {
  const t = await getTranslations("public");
  const accent = company?.accent && HEX.test(company.accent) ? company.accent : null;
  const style = accent ? ({ "--product": accent, "--product-strong": accent } as CSSProperties) : undefined;
  return (
    <div style={style}>
      <PublicShell
        width="md"
        header={
          <div className="flex min-w-0 items-center gap-3">
            {company?.logo_url ? (
              // eslint-disable-next-line @next/next/no-img-element -- company logo from its own settings
              <img
                src={company.logo_url}
                alt=""
                width={40}
                height={40}
                className="size-10 rounded-control object-contain"
              />
            ) : (
              <span
                aria-hidden
                className="grid size-10 place-items-center rounded-control bg-product-soft text-lg font-bold text-product-fg"
              >
                {(company?.name ?? "؟").slice(0, 1)}
              </span>
            )}
            <span className="truncate text-lg font-bold">{company?.name ?? t("company")}</span>
          </div>
        }
        footer={
          <span className="inline-flex items-center gap-2">
            <ProductIcon product={BRAND_ID} size={18} /> {t("poweredBy")}
          </span>
        }
      >
        {children}
      </PublicShell>
    </div>
  );
}
