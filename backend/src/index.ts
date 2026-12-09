import type { Core } from '@strapi/strapi';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';

const TRUCK = 'api::truck.truck';
const ITEM = 'api::item.item';
const CUSTOMER = 'api::customer.customer';

const DASHBOARD_TOKEN_NAME = 'dashboard (read-only)';
const DASHBOARD_PERMISSIONS = [TRUCK, ITEM, CUSTOMER].flatMap((uid) => [`${uid}.find`, `${uid}.findOne`]);

type SeedItem = { ref: string; name?: string; length: number; width: number; height: number; orientation?: unknown };
type SeedData = {
  trucks: { ref: string; name?: string; length: number; width: number; height: number }[];
  customers: { ref: string; name?: string; items: SeedItem[] }[];
};

const DEFAULT_SEED_FILE = 'data/mock-data.json';

/** ref -> documentId for every existing document of a content type. */
async function refIndex(strapi: Core.Strapi, uid: any): Promise<Map<string, string>> {
  const rows = await strapi.db.query(uid).findMany({ select: ['ref', 'documentId'] });
  return new Map(rows.map((r: any) => [r.ref, r.documentId]));
}

/** Create or update a document identified by its unique `ref`. Returns the documentId. */
async function upsert(strapi: Core.Strapi, uid: any, index: Map<string, string>, data: Record<string, unknown>) {
  const docs = strapi.documents(uid);
  const documentId = index.get(data.ref as string);
  if (documentId) {
    await docs.update({ documentId, data } as any);
    return documentId;
  }
  const created = await docs.create({ data } as any);
  index.set(data.ref as string, created.documentId);
  return created.documentId;
}

/**
 * Load trucks/items/customers from a JSON seed file (SEED_DATA_FILE, default: the fictional demo
 * data). Rows are upserted by `ref`; the seed is skipped when the file has not changed.
 */
async function seedData(strapi: Core.Strapi, file: string) {
  const absolute = path.resolve(process.cwd(), file);
  const raw = fs.readFileSync(absolute, 'utf8');
  const hash = crypto.createHash('sha256').update(raw).digest('hex');
  const store = strapi.store({ type: 'core', name: 'cargo-fit' });
  if ((await store.get({ key: 'seed-hash' })) === hash) {
    strapi.log.info(`[cargo-fit] seed file unchanged, skipping (${file})`);
    return;
  }

  const seed: SeedData = JSON.parse(raw);
  const [trucks, items, customers] = await Promise.all([TRUCK, ITEM, CUSTOMER].map((uid) => refIndex(strapi, uid)));

  for (const truck of seed.trucks) await upsert(strapi, TRUCK, trucks, truck);

  const seenItems = new Map<string, string>();
  for (const customer of seed.customers) {
    const itemIds: string[] = [];
    for (const item of customer.items) {
      // an item can belong to several customers; write it only once per seed run
      if (!seenItems.has(item.ref)) seenItems.set(item.ref, await upsert(strapi, ITEM, items, item));
      itemIds.push(seenItems.get(item.ref)!);
    }
    await upsert(strapi, CUSTOMER, customers, { ref: customer.ref, name: customer.name, items: itemIds });
  }

  await store.set({ key: 'seed-hash', value: hash });
  strapi.log.info(
    `[cargo-fit] seeded from ${file}: ${seed.trucks.length} trucks, ${seenItems.size} items, ${seed.customers.length} customers`
  );
}

/**
 * Make sure a read-only API token exists whose secret equals DASHBOARD_API_TOKEN, so the dashboard
 * can be configured from .env without clicking through the admin panel.
 */
async function ensureDashboardToken(strapi: Core.Strapi, secret: string) {
  const tokens = strapi.service('admin::api-token') as any;
  const encryption = strapi.service('admin::encryption') as any;

  let token = await strapi.db.query('admin::api-token').findOne({ where: { name: DASHBOARD_TOKEN_NAME } });
  if (!token) {
    token = await tokens.create({
      name: DASHBOARD_TOKEN_NAME,
      description: 'Used by the cargo-fit dashboard. Managed from DASHBOARD_API_TOKEN in .env.',
      type: 'custom',
      kind: 'content-api',
      lifespan: null,
      permissions: DASHBOARD_PERMISSIONS,
    });
  }

  await strapi.db.query('admin::api-token').update({
    where: { id: token.id },
    data: { accessKey: tokens.hash(secret), encryptedKey: encryption.encrypt(secret) },
  });
  strapi.log.info(`[cargo-fit] API token "${DASHBOARD_TOKEN_NAME}" is in sync with DASHBOARD_API_TOKEN`);
}

export default {
  register(/* { strapi }: { strapi: Core.Strapi } */) {},

  async bootstrap({ strapi }: { strapi: Core.Strapi }) {
    if (process.env.SEED_DATA === 'true') {
      const file = process.env.SEED_DATA_FILE || DEFAULT_SEED_FILE;
      try {
        await seedData(strapi, file);
      } catch (err) {
        strapi.log.error(`[cargo-fit] seeding from ${file} failed: ${(err as Error).message}`);
      }
    }

    const secret = process.env.DASHBOARD_API_TOKEN;
    if (secret) {
      try {
        await ensureDashboardToken(strapi, secret);
      } catch (err) {
        strapi.log.error(`[cargo-fit] could not provision dashboard API token: ${(err as Error).message}`);
      }
    }
  },
};
