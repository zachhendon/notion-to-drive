# Automated Notion to Google Drive Sync

A secure, automated pipeline that scrapes a dynamic (JavaScript-heavy) public Notion page with nested pages and exports them all to google drive. It can also save a folder and all nested pages to a single file for better portability.

## Motivation
**The Problem:** Notion is an excellent tool for storing information, but exporting it automatically is difficult. Tools like Zapier struggle with syncing the many recursively nested pages in a notion workspace. Moving this data to google drive makes it much easier to integrate with other tools  - for example, one can now easily upload their notes to ChatGPT as context.

**The Solution:** This tool runs a "headless" browser (Chromium) to fully render the dynamic Notion page, scrape the content, clean it into Markdown, and upload it to Google Drive. It uses Terraform to automatically deploy this web scraper to AWS Lambda where it will run automatically every morning.

## Setup Guide

### 1. AWS Setup

### 2. Configure `config.yaml`

### 3. Deployment