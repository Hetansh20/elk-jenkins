pipeline {
    agent any

    options {
        disableConcurrentBuilds()
        timestamps()
        timeout(time: 15, unit: 'MINUTES')
        skipDefaultCheckout(true)
        buildDiscarder(logRotator(numToKeepStr: '20'))
    }

    environment {
        DEPLOY_DIR = '/data/devops/elk-jenkins'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
            }
        }

        stage('Validate Repository') {
            steps {
                sh '''
                    set -eu
                    git diff --check HEAD
                    bash -n deploy.sh
                    bash -n scripts/setup.sh
                    python3 -m py_compile scripts/initialize_elk.py
                    echo "Repository validation: PASS"
                '''
            }
        }

        stage('Deployment Preflight') {
            steps {
                dir(env.DEPLOY_DIR) {
                    sh 'bash deploy.sh'
                }
            }
        }
    }

    post {
        success {
            echo 'ELK validation completed successfully.'
        }
        failure {
            echo 'ELK validation failed. No deployment performed.'
        }
        always {
            echo 'Pipeline execution completed.'
        }
    }
}
