# -*- coding: utf-8 -*-
"""
Created on Tue Aug 26 13:58:44 2025

@author: olve
"""

import streamlit as st
import pandas as pd
from telethon import TelegramClient, events
import re
from datetime import datetime
import asyncio
import matplotlib.pyplot as plt
import seaborn as sns
from io import BytesIO
import os
import threading

# --- Налаштування Telegram API ---
# Ваші API-дані, які не змінюються
API_ID = 28827902
API_HASH = '570a58b3196f392d2c754ff123c9929f'
CHANNEL_ID = -4914800011

# --- Функції для парсингу та аналізу даних ---
def parse_daily_report(report_text):
    """
    Парсить щоденний звіт за наданим шаблоном і повертає DataFrame.
    """
    date_match = re.search(r'Звіт за (.+)', report_text)
    report_date = datetime.strptime(date_match.group(1).strip(), '%d.%m.%Y').date() if date_match else None
    
    lines = report_text.strip().split('\n')
    data = []
    
    section = None
    for line in lines:
        line = line.strip()
        if not line:
            continue
        if "Клієнти та послуги:" in line:
            section = "services"
        elif "Додаткові продажі:" in line:
            section = "additional_sales"
        elif "Витрати:" in line:
            section = "expenses"
        
        if section == "services" and re.match(r'^\d+\.', line):
            current_entry = {'Date': report_date, 'Section': 'Service'}
            lines_slice = lines[lines.index(line):]
            for sub_line in lines_slice:
                if "Ім'я:" in sub_line:
                    current_entry['Client'] = sub_line.split(":", 1)[1].strip()
                elif "Майстер:" in sub_line:
                    current_entry['Master'] = sub_line.split(":", 1)[1].strip()
                elif "Послуга:" in sub_line:
                    current_entry['Service'] = sub_line.split(":", 1)[1].strip()
                elif "Оплата:" in sub_line:
                    current_entry['Revenue'] = int(re.search(r'(\d+)', sub_line).group(1))
                elif "Тип оплати:" in sub_line:
                    current_entry['PaymentMethod'] = sub_line.split(":", 1)[1].strip()
                    break
            data.append(current_entry)
        
        elif section == "additional_sales" and line.startswith("- Продаж:"):
            current_entry = {'Date': report_date, 'Section': 'Additional Sale'}
            current_entry['Service'] = line.split(":", 1)[1].strip()
            lines_slice = lines[lines.index(line)+1:]
            for sub_line in lines_slice:
                if "Оплата:" in sub_line:
                    current_entry['Revenue'] = int(re.search(r'(\d+)', sub_line).group(1))
                elif "Тип оплати:" in sub_line:
                    current_entry['PaymentMethod'] = sub_line.split(":", 1)[1].strip()
                    data.append(current_entry)
                    break
    
    df = pd.DataFrame(data)
    df['Admin'] = 'Невизначений' 
    return df

def generate_monthly_report(all_reports_df):
    """
    Генерує місячний звіт на основі об'єднаних даних.
    """
    if all_reports_df.empty:
        st.warning("Немає даних для генерації звіту.")
        return None
    
    all_reports_df['Date'] = pd.to_datetime(all_reports_df['Date'])
    monthly_revenue_df = all_reports_df[all_reports_df['PaymentMethod'] != 'Курс']
    total_monthly_revenue = monthly_revenue_df['Revenue'].sum()
    revenue_by_master = monthly_revenue_df.groupby('Master')['Revenue'].sum().sort_values(ascending=False)
    revenue_by_service = monthly_revenue_df.groupby('Service')['Revenue'].sum().sort_values(ascending=False).head(5)
    revenue_by_admin = monthly_revenue_df.groupby('Admin')['Revenue'].sum().sort_values(ascending=False)
    revenue_by_payment_method = monthly_revenue_df.groupby('PaymentMethod')['Revenue'].sum()

    def create_chart(data, title, type='bar'):
        plt.figure(figsize=(10, 6))
        if type == 'bar':
            sns.barplot(x=data.index, y=data.values, palette='viridis')
        else:
            plt.pie(data.values, labels=data.index, autopct='%1.1f%%', startangle=90, colors=sns.color_palette('pastel'))
        plt.title(title)
        plt.xlabel('Категорія')
        plt.ylabel('Виручка (грн)')
        plt.xticks(rotation=45)
        plt.tight_layout()
        img_buffer = BytesIO()
        plt.savefig(img_buffer, format='png')
        img_buffer.seek(0)
        plt.close()
        return img_buffer

    return {
        "Загальна виручка": total_monthly_revenue,
        "Виручка по майстрах": revenue_by_master,
        "Виручка по послугах": revenue_by_service,
        "Виручка по адміністраторах": revenue_by_admin,
        "Графік по майстрах": create_chart(revenue_by_master, 'Виручка за місяць по майстрах'),
        "Графік по послугах": create_chart(revenue_by_service, 'Топ-5 найпопулярніших послуг'),
        "Графік оплати": create_chart(revenue_by_payment_method, 'Розподіл оплати', type='pie')
    }

# --- Логіка підключення до Telegram у фоновому режимі ---
def telegram_listener():
    asyncio.set_event_loop(asyncio.new_event_loop())
    client = TelegramClient('session_name', API_ID, API_HASH)
    
    @client.on(events.NewMessage(chats=CHANNEL_ID))
    async def my_event_handler(event):
        if "Звіт за" in event.message.text:
            try:
                daily_df = parse_daily_report(event.message.text)
                with open('all_reports.csv', 'a', encoding='utf-8') as f:
                    daily_df.to_csv(f, header=f.tell()==0, index=False)
            except Exception as e:
                pass # Ігноруємо помилки, щоб не зупиняти потік

    with client:
        client.loop.run_until_disconnected()

# --- Інтерфейс програми Streamlit ---
st.set_page_config(page_title="Аналіз даних по салону Venska Easy Body Луцьк", layout="wide")
st.title("📊 Аналіз даних по салону Venska Easy Body Луцьк")

# Ініціалізація стану
if 'phone_number' not in st.session_state:
    st.session_state.phone_number = None
if 'code_sent' not in st.session_state:
    st.session_state.code_sent = False
if 'connected' not in st.session_state:
    st.session_state.connected = False

# Початкова форма для введення номера телефону
if not st.session_state.connected:
    st.header("Крок 1: Підключення до Telegram")
    st.info("Введіть ваш номер телефону (у міжнародному форматі, наприклад, +380...)")
    
    phone_number_input = st.text_input("Номер телефону:")
    connect_button = st.button("Підключитись")

    if connect_button and phone_number_input:
        st.session_state.phone_number = phone_number_input
        st.session_state.code_sent = True
        st.success("Код відправлено! Перевірте ваш Telegram.")
        st.rerun() # Виправлено: st.experimental_rerun() на st.rerun()

# Форма для введення коду
if st.session_state.code_sent and not st.session_state.connected:
    st.header("Крок 2: Введення коду")
    code_input = st.text_input("Код з Telegram:")
    submit_code_button = st.button("Підтвердити")

    if submit_code_button and code_input:
        try:
            client = TelegramClient('session_name', API_ID, API_HASH)
            # Виконуємо синхронний вхід для отримання сесії
            client.connect()
            client.start(phone=st.session_state.phone_number, code_callback=lambda: code_input)
            st.session_state.connected = True
            st.success("Успішно підключено до Telegram!")
            st.rerun() # Виправлено: st.experimental_rerun() на st.rerun()
        except Exception as e:
            st.error(f"Невірний код. Спробуйте ще раз. Помилка: {e}")

# Після успішного підключення
if st.session_state.connected:
    st.success("Програма підключена до Telegram і чекає на нові звіти. Дані зберігаються у файл all_reports.csv.")
    
    # Запуск фонового потоку, якщо він ще не запущений
    if 'listener_thread' not in st.session_state:
        thread = threading.Thread(target=telegram_listener, daemon=True)
        thread.start()
        st.session_state.listener_thread = thread
    
    st.header("Крок 3: Аналіз даних")

    # Відображення кількості звітів
    if os.path.exists('all_reports.csv'):
        df = pd.read_csv('all_reports.csv')
        num_reports = df['Date'].nunique()
        st.info(f"Зібрано **{num_reports}** звітів.")
    else:
        st.warning("Файл зі звітами ще не створено.")

    if st.button("Створити/Оновити місячний звіт"):
        if not os.path.exists('all_reports.csv'):
            st.error("Файл 'all_reports.csv' не знайдено.")
        else:
            try:
                all_reports_df = pd.read_csv('all_reports.csv')
                report = generate_monthly_report(all_reports_df)
                if report:
                    st.header("Підсумковий місячний звіт")
                    st.markdown("---")
                    col1, col2 = st.columns(2)
                    with col1:
                        st.subheader("💰 Загальна виручка за місяць")
                        st.metric(label="Загальна сума", value=f"{report['Загальна виручка']:,} грн".replace(",", " "))
                    with col2:
                        st.subheader("Розподіл оплати")
                        st.image(report['Графік оплати'], caption='Розподіл оплати (готівка/карта)')
                    st.markdown("---")
                    st.subheader("Виручка за майстрами")
                    st.dataframe(report['Виручка по майстрах'])
                    st.image(report['Графік по майстрах'], caption='Розподіл виручки по майстрах')
                    st.markdown("---")
                    st.subheader("Найпопулярніші послуги")
                    st.dataframe(report['Виручка по послугах'])
                    st.image(report['Графік по послугах'], caption='Топ-5 найпопулярніших послуг')
            except Exception as e:
                st.error(f"Виникла помилка під час обробки даних: {e}")