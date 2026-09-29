-- 쇼핑몰 예제 스키마 (강의 실습용)
CREATE TABLE product (
    product_id SERIAL PRIMARY KEY,
    name VARCHAR(100),
    price INTEGER,
    stock INTEGER DEFAULT 0
);

CREATE TABLE orders (
    order_id SERIAL PRIMARY KEY,
    product_id INTEGER REFERENCES product(product_id),
    qty INTEGER,
    created_at TIMESTAMP DEFAULT now()
);
