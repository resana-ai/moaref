import { PageTitle } from "@resana/ui/page-art";
import { Card, CardContent } from "@resana/ui/card";
import { ProductIcon } from "@resana/ui/product-icon";
import { getTranslations, setRequestLocale } from "next-intl/server";
import { PublicFrame } from "@/components/public-frame";
import { BRAND_ID } from "@/lib/constants";
import { JoinForm } from "./join-form";

type Props = { params: Promise<{ locale: string; token: string }> };

export async function generateMetadata({ params }: Props) {
  const { locale } = await params;
  const t = await getTranslations({ locale, namespace: "public.join" });
  return { title: t("title"), robots: { index: false } };
}

/** Joining needs "Sign in with Resana" (the proxy sends people there first and back here). */
export default async function JoinPage({ params }: Props) {
  const { locale, token } = await params;
  setRequestLocale(locale);
  const t = await getTranslations("public.join");
  return (
    <PublicFrame>
      <Card>
        <CardContent className="flex flex-col items-center gap-4 pt-6 text-center">
          <ProductIcon product={BRAND_ID} size={72} />
          <PageTitle className="text-2xl font-bold" device="network" center>
            {t("heading")}
          </PageTitle>
          <p className="text-sm leading-7 text-muted">{t("body")}</p>
          <ul className="flex flex-col gap-1 text-start text-sm">
            {(["links", "track", "reward"] as const).map((k) => (
              <li key={k}>✓ {t(`points.${k}`)}</li>
            ))}
          </ul>
          <JoinForm token={token} />
        </CardContent>
      </Card>
    </PublicFrame>
  );
}
