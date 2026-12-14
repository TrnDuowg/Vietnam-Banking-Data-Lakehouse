/**
 * @spec dac-ta-ky-thuat/SPEC_13_BANKING_MEDIA_INTELLIGENCE_SEARCH_PORTAL_SPEC.md
 * Schema.org JSON-LD Structured Data (WebSite, BreadcrumbList, NewsArticle) with DOM XSS Sanitization.
 * Grounded on empirical DOM reconnaissance of CafeF & VnExpress Ebank.
 */
import React from 'react'
import type { NewsArticleItem, BreakingNewsItem } from '../../api'

export interface NewsSeoStructuredDataProps {
  selectedCategory?: string
  selectedSymbol?: string
  article?: NewsArticleItem | BreakingNewsItem | null
}

/**
 * Escapes `<`, `>`, and `&` as Unicode sequences so untrusted article titles/summaries
 * can never break out of `<script type="application/ld+json">` (DOM XSS protection).
 */
export function serializeSafeJsonLd(payload: unknown): string {
  return JSON.stringify(payload)
    .replace(/</g, '\\u003c')
    .replace(/>/g, '\\u003e')
    .replace(/&/g, '\\u0026')
}

export const NewsSeoStructuredData: React.FC<NewsSeoStructuredDataProps> = ({
  selectedCategory = 'ALL',
  selectedSymbol = 'ALL',
  article = null,
}) => {
  const canonicalUrl =
    typeof window !== 'undefined'
      ? window.location.href
      : 'https://banking-lakehouse.vn/news'

  const websitePayload = {
    '@context': 'https://schema.org',
    '@type': 'WebSite',
    name: 'Vietnam Banking Data Lakehouse Media Intelligence',
    url: 'https://banking-lakehouse.vn/news',
  }

  const breadcrumbPayload = {
    '@context': 'https://schema.org',
    '@type': 'BreadcrumbList',
    itemListElement: [
      {
        '@type': 'ListItem',
        position: 1,
        name: 'Vietnam Banking Data Lakehouse',
        item: 'https://banking-lakehouse.vn/',
      },
      {
        '@type': 'ListItem',
        position: 2,
        name: 'Tình báo Truyền thông & Tin tức Ngân hàng',
        item: 'https://banking-lakehouse.vn/news',
      },
      ...(selectedCategory && selectedCategory !== 'ALL'
        ? [
            {
              '@type': 'ListItem',
              position: 3,
              name: selectedCategory,
              item: `https://banking-lakehouse.vn/news?topic=${encodeURIComponent(selectedCategory)}`,
            },
          ]
        : []),
    ],
  }

  const articlePayload = article
    ? {
        '@context': 'https://schema.org',
        '@type': 'NewsArticle',
        mainEntityOfPage: {
          '@type': 'WebPage',
          '@id': article.url || canonicalUrl,
        },
        headline: article.title,
        description: ('summary' in article && article.summary) ? article.summary : article.title,
        image: {
          '@type': 'ImageObject',
          url:
            ('image_url' in article && article.image_url) ||
            `https://img.vietstock.vn/logo/${article.symbol || 'VCB'}.png`,
          width: 1200,
          height: 630,
        },
        datePublished: article.published_at,
        author: {
          '@type': 'Organization',
          name: ('source' in article && article.source) ? article.source : 'Vietnam Banking Data Lakehouse',
        },
        publisher: {
          '@type': 'Organization',
          name: 'Vietnam Banking Data Lakehouse Media Intelligence',
        },
        keywords: [
          article.symbol,
          selectedSymbol,
          ('banking_topic_code' in article && article.banking_topic_code) || 'BANKING',
          `CMIS:${(article.cmis_score ?? 0).toFixed(1)}`,
        ].filter(Boolean),
      }
    : null

  return (
    <>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: serializeSafeJsonLd(websitePayload),
        }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{
          __html: serializeSafeJsonLd(breadcrumbPayload),
        }}
      />
      {articlePayload && (
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: serializeSafeJsonLd(articlePayload),
          }}
        />
      )}
    </>
  )
}
