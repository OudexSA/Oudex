-- DEPRECATED: ce fichier n'est plus utilisé par l'application.
-- La base est créée/migrée dynamiquement via app/db.py (_ensure_schema/_migrate_schema).
-- Gardé uniquement pour référence historique.

PRAGMA foreign_keys=ON;

-- ===== Reference / Master data =====
CREATE TABLE IF NOT EXISTS companies (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL UNIQUE,
  active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS cities (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  country TEXT,
  active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS clients (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER,
  name TEXT NOT NULL,
  address TEXT,
  city TEXT,
  city_id INTEGER,
  phone TEXT,
  email TEXT,
  nif TEXT,
  nis TEXT,
  rc TEXT,
  art_impo TEXT,
  rib TEXT,
  is_partner INTEGER NOT NULL DEFAULT 0,
  role TEXT,
  payment_terms TEXT DEFAULT 'NET30',
  active INTEGER NOT NULL DEFAULT 1,
  FOREIGN KEY(company_id) REFERENCES companies(id),
  FOREIGN KEY(city_id) REFERENCES cities(id)
);

CREATE TABLE IF NOT EXISTS suppliers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER,
  name TEXT NOT NULL,
  category TEXT DEFAULT 'OTHER',
  phone TEXT,
  email TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  FOREIGN KEY(company_id) REFERENCES companies(id)
);

CREATE TABLE IF NOT EXISTS transporters (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,
  name TEXT NOT NULL,
  phone TEXT,
  active INTEGER NOT NULL DEFAULT 1,
  FOREIGN KEY(company_id) REFERENCES companies(id)
);

CREATE TABLE IF NOT EXISTS products (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,
  sku TEXT,
  name TEXT NOT NULL,
  unit TEXT DEFAULT 'KG',
  default_price REAL DEFAULT 0,
  active INTEGER NOT NULL DEFAULT 1,
  UNIQUE(company_id, sku),
  FOREIGN KEY(company_id) REFERENCES companies(id)
);

-- ===== Lookups =====
CREATE TABLE IF NOT EXISTS shipment_statuses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS payment_methods (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label TEXT NOT NULL UNIQUE,
  active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS expense_categories (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label TEXT NOT NULL UNIQUE,
  active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS currencies (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  code TEXT NOT NULL UNIQUE
);

-- ===== Operations =====
CREATE TABLE IF NOT EXISTS shipments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,
  export_no TEXT,
  -- Référence émise par le partenaire (ex: "2334"), utilisée pour la réconciliation
  partner_ref TEXT,
  date TEXT NOT NULL,
  transporter_id INTEGER,
  truck_no TEXT NOT NULL,
  trailer_no TEXT,
  plomb TEXT,
  driver_name TEXT,
  driver_phone TEXT,
  driver2_enabled INTEGER DEFAULT 0,
  driver2_name TEXT,
  driver2_phone TEXT,
  destination_text TEXT,
  commodity TEXT,
  package_type TEXT,
  gross_weight REAL DEFAULT 0,
  box_count INTEGER DEFAULT 0,
  arrival_weight REAL DEFAULT 0,
  unit_price REAL DEFAULT 0,
  sale_mode TEXT,
  client_id INTEGER,
  partner_id INTEGER,
  notes TEXT,
  status_id INTEGER,
  active INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(company_id) REFERENCES companies(id),
  FOREIGN KEY(client_id) REFERENCES clients(id),
  FOREIGN KEY(partner_id) REFERENCES clients(id),
  FOREIGN KEY(transporter_id) REFERENCES transporters(id),
  FOREIGN KEY(status_id) REFERENCES shipment_statuses(id)
);


-- 1 ligne par expédition (shipments.id)
CREATE TABLE IF NOT EXISTS carrier_debts (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  shipment_id INTEGER NOT NULL UNIQUE,
  transport_cost REAL DEFAULT 0,
  currency_id INTEGER,
  transfer_fee REAL DEFAULT 0,
  advance_amount REAL DEFAULT 0,
  closed_flag INTEGER DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  active INTEGER NOT NULL DEFAULT 1,
  FOREIGN KEY(shipment_id) REFERENCES shipments(id) ON DELETE CASCADE,
  FOREIGN KEY(currency_id) REFERENCES currencies(id)
);

CREATE TABLE IF NOT EXISTS shipment_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  shipment_id INTEGER NOT NULL,
  product_id INTEGER,
  description TEXT,
  qty REAL DEFAULT 0,
  weight_kg REAL DEFAULT 0,
  unit_price REAL DEFAULT 0,
  FOREIGN KEY(shipment_id) REFERENCES shipments(id) ON DELETE CASCADE,
  FOREIGN KEY(product_id) REFERENCES products(id)
);

-- ===== Invoices =====
CREATE TABLE IF NOT EXISTS invoice_statuses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  label TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS invoices (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,
  invoice_no TEXT NOT NULL,
  date TEXT NOT NULL,
  client_id INTEGER NOT NULL,
  currency_id INTEGER NOT NULL,
  invoice_recipient_mode TEXT DEFAULT 'client',
  invoice_recipient_id INTEGER,
  vat_rate REAL DEFAULT 0,          -- 0 أو 0.04 أو custom
  discount_rate REAL DEFAULT 0,
  notes TEXT,
  status_id INTEGER,
  total_ht REAL DEFAULT 0,
  total_ttc REAL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  UNIQUE(company_id, invoice_no),
  FOREIGN KEY(company_id) REFERENCES companies(id),
  FOREIGN KEY(client_id) REFERENCES clients(id),
  FOREIGN KEY(currency_id) REFERENCES currencies(id),
  FOREIGN KEY(status_id) REFERENCES invoice_statuses(id)
);

CREATE TABLE IF NOT EXISTS invoice_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  invoice_id INTEGER NOT NULL,
  product_id INTEGER,
  description TEXT,
  qty REAL DEFAULT 0,
  unit_price REAL DEFAULT 0,
  total REAL DEFAULT 0,
  FOREIGN KEY(invoice_id) REFERENCES invoices(id) ON DELETE CASCADE,
  FOREIGN KEY(product_id) REFERENCES products(id)
);

CREATE TABLE IF NOT EXISTS payments (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  invoice_id INTEGER NOT NULL,
  date TEXT NOT NULL,
  method_id INTEGER,
  amount REAL NOT NULL,
  notes TEXT,
  FOREIGN KEY(invoice_id) REFERENCES invoices(id) ON DELETE CASCADE,
  FOREIGN KEY(method_id) REFERENCES payment_methods(id)
);

-- ===== Expenses =====
CREATE TABLE IF NOT EXISTS expenses (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  company_id INTEGER NOT NULL,
  date TEXT NOT NULL,
  category_id INTEGER,
  supplier_id INTEGER,
  amount REAL NOT NULL,
  currency_id INTEGER NOT NULL,
  notes TEXT,
  FOREIGN KEY(company_id) REFERENCES companies(id),
  FOREIGN KEY(category_id) REFERENCES expense_categories(id),
  FOREIGN KEY(supplier_id) REFERENCES suppliers(id),
  FOREIGN KEY(currency_id) REFERENCES currencies(id)
);
